"""Read-only cTrader Open API transport.

The SDK is optional and imported lazily.  Repository callers see only the
synchronous SymbolTransport and HistoricalTrendbarTransport contracts.
"""

from __future__ import annotations

import threading
import time
from collections.abc import Callable
from concurrent.futures import Future, TimeoutError as FutureTimeout
from dataclasses import dataclass
from math import isfinite
from typing import Any, Protocol
from uuid import uuid4

from .config import CTraderConfig
from .models import Timeframe
from .timeframes import coerce_timeframe


class CTraderTransportError(Exception):
    """Base class for sanitized read-only transport failures."""


class CTraderConfigurationError(CTraderTransportError):
    """The configured read-only session is invalid."""


class CTraderAuthenticationError(CTraderTransportError):
    """Application or view-only account authentication failed."""


class CTraderConnectionError(CTraderTransportError):
    """The environment connection failed or was closed."""


class CTraderProtocolError(CTraderTransportError):
    """The server returned an unexpected or mismatched protocol response."""


class CTraderRequestTimeout(CTraderTransportError):
    """A bounded transport request exceeded its timeout."""


class CTraderRateLimitError(CTraderTransportError):
    """The server rejected a request for exceeding its rate limit."""


class CTraderTransportClosed(CTraderTransportError):
    """The transport or its worker has been closed."""


@dataclass(frozen=True)
class CTraderSessionIdentity:
    """Non-secret identity for one account facade on one environment."""

    environment: str
    account_id: int
    client_id: str

    def __post_init__(self) -> None:
        if self.environment not in {"demo", "live"}:
            raise CTraderConfigurationError(
                "cTrader session environment must be exactly 'demo' or 'live'"
            )
        if (
            isinstance(self.account_id, bool)
            or not isinstance(self.account_id, int)
            or self.account_id <= 0
        ):
            raise CTraderConfigurationError("cTrader session account_id must be positive")
        if not isinstance(self.client_id, str) or not self.client_id.strip():
            raise CTraderConfigurationError("cTrader session client_id must be non-blank")


@dataclass(frozen=True)
class SDKBindings:
    """Lazily loaded SDK classes/constants, injectable in offline tests."""

    Client: type
    EndPoints: type
    TcpProtocol: type
    protobuf: Any
    reactor: Any
    defer: Any
    LoopingCall: type
    stop_client_service: Callable[[object], object]
    messages: dict[str, type]
    periods: dict[Timeframe, int]
    scope_view: int
    scope_trade: int
    rate_limit_error_codes: frozenset[str]

    def message(self, name: str) -> type:
        try:
            return self.messages[name]
        except KeyError as exc:
            raise CTraderConfigurationError(
                f"ctrader-open-api does not provide required message {name}"
            ) from exc


def load_sdk_bindings() -> SDKBindings:
    """Load the official SDK only when a real transport is first used."""

    try:
        from ctrader_open_api import Client, EndPoints, Protobuf, TcpProtocol
        from ctrader_open_api.messages import (
            OpenApiCommonMessages_pb2 as common_messages,
            OpenApiMessages_pb2 as api_messages,
            OpenApiModelMessages_pb2 as model_messages,
        )
        from twisted.application.internet import ClientService
        from twisted.internet import defer, reactor
        from twisted.internet.task import LoopingCall
    except ImportError as exc:
        raise CTraderConfigurationError(
            "ctrader-open-api is required for the real cTrader transport; "
            "install the optional ctrader dependency"
        ) from exc

    names = (
        "ProtoOAApplicationAuthReq",
        "ProtoOAApplicationAuthRes",
        "ProtoOAGetAccountListByAccessTokenReq",
        "ProtoOAGetAccountListByAccessTokenRes",
        "ProtoOAAccountAuthReq",
        "ProtoOAAccountAuthRes",
        "ProtoOASymbolsListReq",
        "ProtoOASymbolsListRes",
        "ProtoOASymbolByIdReq",
        "ProtoOASymbolByIdRes",
        "ProtoOAGetTrendbarsReq",
        "ProtoOAGetTrendbarsRes",
        "ProtoOASubscribeSpotsReq",
        "ProtoOASubscribeSpotsRes",
        "ProtoOAUnsubscribeSpotsReq",
        "ProtoOAUnsubscribeSpotsRes",
        "ProtoOASpotEvent",
        "ProtoOAErrorRes",
        "ProtoErrorRes",
        "ProtoHeartbeatEvent",
    )
    modules = (common_messages, api_messages, model_messages)
    messages = {
        name: next(getattr(module, name) for module in modules if hasattr(module, name))
        for name in names
    }
    return SDKBindings(
        Client=Client,
        EndPoints=EndPoints,
        TcpProtocol=TcpProtocol,
        protobuf=Protobuf,
        reactor=reactor,
        defer=defer,
        LoopingCall=LoopingCall,
        stop_client_service=ClientService.stopService,
        messages=messages,
        periods={
            Timeframe.M1: model_messages.M1,
            Timeframe.M5: model_messages.M5,
            Timeframe.M15: model_messages.M15,
            Timeframe.H1: model_messages.H1,
            Timeframe.H4: model_messages.H4,
            Timeframe.D1: model_messages.D1,
        },
        scope_view=model_messages.SCOPE_VIEW,
        scope_trade=model_messages.SCOPE_TRADE,
        rate_limit_error_codes=frozenset({"REQUEST_FREQUENCY_EXCEEDED"}),
    )


class _RateLimiter:
    def __init__(
        self,
        requests_per_second: int,
        *,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self._interval = 1.0 / requests_per_second
        self._clock = clock
        self._sleeper = sleeper
        self._next_allowed = 0.0
        self._lock = threading.Lock()

    def acquire(self) -> None:
        with self._lock:
            now = self._clock()
            delay = max(0.0, self._next_allowed - now)
            self._next_allowed = max(now, self._next_allowed) + self._interval
        if delay:
            self._sleeper(delay)


class CTraderWorkerProtocol(Protocol):
    bindings: SDKBindings

    def acquire(self, identity: CTraderSessionIdentity) -> None: ...

    def authenticate(self, config: CTraderConfig, timeout: float) -> None: ...

    def request(
        self,
        identity: CTraderSessionIdentity,
        request: object,
        *,
        operation: str,
        timeout: float,
        historical: bool,
    ) -> object: ...

    def release(self, identity: CTraderSessionIdentity) -> None: ...

    def subscribe_spots(
        self,
        identity: CTraderSessionIdentity,
        symbol_ids: tuple[int, ...],
        callback: Callable[[object], None],
        timeout: float,
    ) -> str: ...

    def unsubscribe_spots(
        self,
        identity: CTraderSessionIdentity,
        symbol_ids: tuple[int, ...],
        subscription_id: str,
        timeout: float,
    ) -> None: ...


def _field_present(value: object, field: str) -> bool:
    has_field = getattr(value, "HasField", None)
    if callable(has_field):
        try:
            return bool(has_field(field))
        except (KeyError, ValueError):
            return False
    return getattr(value, field, None) is not None


class _EnvironmentConnection:
    def __init__(
        self,
        environment: str,
        client_id: str,
        bindings: SDKBindings,
    ) -> None:
        self.environment = environment
        self.client_id = client_id
        self.bindings = bindings
        self.client: Any | None = None
        self.protocol: Any | None = None
        self.heartbeat_loop: Any | None = None
        self.connected = False
        self.closed = False
        self.application_authenticated = False
        self._request_number = 0
        self._failure: CTraderConnectionError | None = None
        self._spot_subscribers: dict[
            str, tuple[CTraderSessionIdentity, frozenset[int], Callable[[object], None]]
        ] = {}

    def _ensure_client(self) -> None:
        if self.closed:
            raise CTraderTransportClosed("cTrader environment connection is closed")
        if self.client is not None:
            return
        host = (
            self.bindings.EndPoints.PROTOBUF_LIVE_HOST
            if self.environment == "live"
            else self.bindings.EndPoints.PROTOBUF_DEMO_HOST
        )
        self.client = self.bindings.Client(
            host,
            self.bindings.EndPoints.PROTOBUF_PORT,
            self.bindings.TcpProtocol,
            retryPolicy=None,
            numberOfMessagesToSendPerSecond=50,
        )
        self.client.setConnectedCallback(self._connected)
        self.client.setDisconnectedCallback(self._disconnected)
        set_message_callback = getattr(self.client, "setMessageReceivedCallback", None)
        if callable(set_message_callback):
            set_message_callback(self._message_received)
        self.client.startService()

    def _connected(self, client: object) -> None:
        self.connected = True
        self._failure = None
        when_connected = getattr(client, "whenConnected", None)
        if callable(when_connected):
            deferred = when_connected()
            deferred.addCallback(self._set_protocol)
        self._start_heartbeat()

    def _set_protocol(self, protocol: object) -> object:
        self.protocol = protocol
        return protocol

    def _disconnected(self, _client: object, _reason: object) -> None:
        self.connected = False
        self.protocol = None
        self._stop_heartbeat()
        self._failure = CTraderConnectionError(f"cTrader {self.environment} connection closed")
        self._stop_client()

    def _stop_client(self) -> None:
        if self.client is not None:
            self.bindings.stop_client_service(self.client)

    def _stop_after_connection_failure(self, failure: object) -> object:
        if not self.connected:
            self._stop_client()
        return failure

    def _start_heartbeat(self) -> None:
        if self.heartbeat_loop is not None:
            return
        self.heartbeat_loop = self.bindings.LoopingCall(self._heartbeat)
        self.heartbeat_loop.start(10, now=False)

    def _stop_heartbeat(self) -> None:
        loop = self.heartbeat_loop
        self.heartbeat_loop = None
        if loop is not None and getattr(loop, "running", False):
            loop.stop()

    def _heartbeat(self) -> None:
        if self.connected and self.protocol is not None:
            self.protocol.heartbeat()

    def _message_received(self, _client: object, message: object) -> None:
        if hasattr(message, "payloadType") and hasattr(message, "payload"):
            message = self.bindings.protobuf.extract(message)
        if not isinstance(message, self.bindings.message("ProtoOASpotEvent")):
            return
        account_id = int(getattr(message, "ctidTraderAccountId", 0))
        symbol_id = int(getattr(message, "symbolId", 0))
        for identity, symbol_ids, callback in tuple(self._spot_subscribers.values()):
            if identity.account_id == account_id and symbol_id in symbol_ids:
                try:
                    callback(message)
                except Exception:
                    continue

    def _next_client_message_id(self, account_id: int, operation: str) -> str:
        self._request_number += 1
        return f"{self.environment}:{account_id}:{self._request_number}:{operation}"

    def _decode_response(
        self,
        response: object,
        expected_name: str,
        *,
        operation: str,
        account_id: int | None,
    ) -> object:
        if hasattr(response, "payloadType") and hasattr(response, "payload"):
            response = self.bindings.protobuf.extract(response)
        error_types = {
            self.bindings.message("ProtoOAErrorRes"),
            self.bindings.message("ProtoErrorRes"),
        }
        if type(response) in error_types:
            code = str(getattr(response, "errorCode", "") or "UNKNOWN")
            if code in self.bindings.rate_limit_error_codes:
                raise CTraderRateLimitError(f"{operation} rate limit exceeded")
            if operation in {"application_auth", "account_list", "account_auth"}:
                raise CTraderAuthenticationError(
                    f"cTrader {operation} failed with protocol error {code}"
                )
            raise CTraderProtocolError(f"{operation} failed with protocol error {code}")

        expected_type = self.bindings.message(expected_name)
        if not isinstance(response, expected_type):
            raise CTraderProtocolError(f"{operation} returned an unexpected protocol response")
        if account_id is not None:
            if not _field_present(response, "ctidTraderAccountId"):
                raise CTraderProtocolError(f"{operation} response omitted its account identity")
            if int(response.ctidTraderAccountId) != account_id:
                raise CTraderProtocolError(
                    f"{operation} response account identity did not match the request"
                )
        return response

    def _send(
        self,
        request: object,
        expected_name: str,
        *,
        account_id: int | None,
        operation: str,
        timeout: float,
    ) -> Any:
        self._ensure_client()
        if self._failure is not None:
            raise self._failure
        request_id = self._next_client_message_id(account_id or 0, operation)
        deferred = self.client.send(
            request,
            clientMsgId=request_id,
            responseTimeoutInSeconds=timeout,
        )
        deferred.addCallback(
            lambda response: self._decode_response(
                response,
                expected_name,
                operation=operation,
                account_id=account_id,
            )
        )
        deferred.addErrback(self._stop_after_connection_failure)
        return deferred

    def authenticate(self, config: CTraderConfig, timeout: float) -> Any:
        client_id, client_secret, access_token, account_id, _ = config.transport_values()
        if client_id != self.client_id:
            raise CTraderConfigurationError(
                f"cTrader {self.environment} connection is bound to another client"
            )

        defer = self.bindings.defer

        @defer.inlineCallbacks
        def flow() -> Any:
            if not self.application_authenticated:
                application_request = self.bindings.message("ProtoOAApplicationAuthReq")(
                    clientId=client_id,
                    clientSecret=client_secret,
                )
                yield self._send(
                    application_request,
                    "ProtoOAApplicationAuthRes",
                    account_id=None,
                    operation="application_auth",
                    timeout=timeout,
                )
                self.application_authenticated = True

            account_list_request = self.bindings.message("ProtoOAGetAccountListByAccessTokenReq")(
                accessToken=access_token
            )
            account_list = yield self._send(
                account_list_request,
                "ProtoOAGetAccountListByAccessTokenRes",
                account_id=None,
                operation="account_list",
                timeout=timeout,
            )
            self._validate_account_list(account_list, account_id)

            account_request = self.bindings.message("ProtoOAAccountAuthReq")(
                ctidTraderAccountId=account_id,
                accessToken=access_token,
            )
            yield self._send(
                account_request,
                "ProtoOAAccountAuthRes",
                account_id=account_id,
                operation="account_auth",
                timeout=timeout,
            )
            return None

        return flow()

    def _validate_account_list(self, response: object, account_id: int) -> None:
        if not _field_present(response, "permissionScope"):
            raise CTraderAuthenticationError(
                "cTrader access token permission scope is missing; "
                "a view-only accounts scope token is required"
            )
        scope = int(response.permissionScope)
        if scope == self.bindings.scope_trade:
            raise CTraderAuthenticationError(
                "cTrader access token has trading scope; "
                "a view-only accounts scope token is required"
            )
        if scope != self.bindings.scope_view:
            raise CTraderAuthenticationError(
                "cTrader access token is not view-only; "
                "a view-only accounts scope token is required"
            )

        accounts = getattr(response, "ctidTraderAccount", None)
        if accounts is None:
            raise CTraderAuthenticationError("cTrader account list is malformed")
        matches = []
        for account in accounts:
            if not _field_present(account, "ctidTraderAccountId") or not _field_present(
                account, "isLive"
            ):
                raise CTraderAuthenticationError("cTrader account list is malformed")
            if int(account.ctidTraderAccountId) == account_id:
                matches.append(account)
        if len(matches) != 1:
            raise CTraderAuthenticationError(
                "configured cTrader account was not found in the access-token account list"
            )
        expected_live = self.environment == "live"
        if bool(matches[0].isLive) != expected_live:
            raise CTraderAuthenticationError(
                "configured cTrader account environment does not match the selected environment"
            )

    def send(
        self,
        identity: CTraderSessionIdentity,
        request: object,
        *,
        operation: str,
        expected_name: str,
        timeout: float,
    ) -> Any:
        return self._send(
            request,
            expected_name,
            account_id=identity.account_id,
            operation=operation,
            timeout=timeout,
        )

    def subscribe_spots(
        self,
        identity: CTraderSessionIdentity,
        symbol_ids: tuple[int, ...],
        callback: Callable[[object], None],
        timeout: float,
    ) -> Any:
        subscription_id = uuid4().hex
        request = self.bindings.message("ProtoOASubscribeSpotsReq")(
            ctidTraderAccountId=identity.account_id,
            symbolId=list(symbol_ids),
            subscribeToSpotTimestamp=True,
        )
        deferred = self.send(
            identity,
            request,
            operation="subscribe_spots",
            expected_name="ProtoOASubscribeSpotsRes",
            timeout=timeout,
        )

        def registered(response: object) -> str:
            self._spot_subscribers[subscription_id] = (identity, frozenset(symbol_ids), callback)
            return subscription_id

        deferred.addCallback(registered)
        return deferred

    def unsubscribe_spots(
        self,
        identity: CTraderSessionIdentity,
        symbol_ids: tuple[int, ...],
        subscription_id: str,
        timeout: float,
    ) -> Any:
        request = self.bindings.message("ProtoOAUnsubscribeSpotsReq")(
            ctidTraderAccountId=identity.account_id,
            symbolId=list(symbol_ids),
        )
        deferred = self.send(
            identity,
            request,
            operation="unsubscribe_spots",
            expected_name="ProtoOAUnsubscribeSpotsRes",
            timeout=timeout,
        )

        def removed(response: object) -> None:
            self._spot_subscribers.pop(subscription_id, None)
            return None

        deferred.addCallback(removed)
        return deferred

    def close(self) -> None:
        self.closed = True
        self._spot_subscribers.clear()
        self._stop_heartbeat()
        self._stop_client()


class CTraderReactorWorker:
    """One process-level Twisted reactor worker shared by all facades."""

    _shared: CTraderReactorWorker | None = None
    _shared_lock = threading.Lock()

    def __init__(
        self,
        *,
        bindings: SDKBindings | None = None,
        clock: Callable[[], float] = time.monotonic,
        sleeper: Callable[[float], None] = time.sleep,
    ) -> None:
        self.bindings = bindings
        self._clock = clock
        self._sleeper = sleeper
        self._connections: dict[str, _EnvironmentConnection] = {}
        self._client_ids: dict[str, str] = {}
        self._references: dict[str, int] = {}
        self._limiters: dict[tuple[str, bool], _RateLimiter] = {}
        self._lock = threading.Lock()
        self._reactor_thread: threading.Thread | None = None
        self._reactor_started = False
        self._stopped = False

    @classmethod
    def shared(cls) -> CTraderReactorWorker:
        with cls._shared_lock:
            if cls._shared is None:
                cls._shared = cls()
            return cls._shared

    @property
    def connection_count(self) -> int:
        return len(self._client_ids)

    @property
    def reference_count(self) -> int:
        return sum(self._references.values())

    def acquire(self, identity: CTraderSessionIdentity) -> None:
        with self._lock:
            if self._stopped:
                raise CTraderTransportClosed("cTrader reactor worker is closed")
            existing = self._client_ids.get(identity.environment)
            if existing is not None and existing != identity.client_id:
                raise CTraderConfigurationError(
                    f"cTrader {identity.environment} connection uses another client"
                )
            self._client_ids.setdefault(identity.environment, identity.client_id)
            self._references[identity.environment] = (
                self._references.get(identity.environment, 0) + 1
            )
            self._limiters.setdefault(
                (identity.environment, True),
                _RateLimiter(5, clock=self._clock, sleeper=self._sleeper),
            )
            self._limiters.setdefault(
                (identity.environment, False),
                _RateLimiter(50, clock=self._clock, sleeper=self._sleeper),
            )

    def _ensure_bindings(self) -> SDKBindings:
        if self.bindings is None:
            self.bindings = load_sdk_bindings()
        return self.bindings

    def _ensure_reactor(self) -> None:
        with self._lock:
            if self._stopped:
                raise CTraderTransportClosed("cTrader reactor worker is closed")
            if self._reactor_started:
                return
            bindings = self._ensure_bindings()
            self._reactor_started = True
            self._reactor_thread = threading.Thread(
                target=bindings.reactor.run,
                kwargs={"installSignalHandlers": False},
                name="ctrader-reactor",
                daemon=True,
            )
            self._reactor_thread.start()

    def _submit(
        self,
        callback: Callable[[], Any],
        *,
        timeout: float,
        operation: str,
    ) -> object:
        self._ensure_reactor()
        future: Future[object] = Future()
        state: dict[str, Any] = {}

        def resolve(value: object) -> object:
            if not future.done():
                future.set_result(value)
            return value

        def reject(failure: object) -> object:
            if hasattr(failure, "value"):
                failure = failure.value
            if isinstance(failure, BaseException):
                if isinstance(failure, CTraderTransportError):
                    error = failure
                elif type(failure).__name__ == "TimeoutError":
                    error = CTraderRequestTimeout(f"{operation} timed out")
                else:
                    error = CTraderConnectionError(f"{operation} failed")
            else:
                error = CTraderConnectionError(f"{operation} failed")
            if not future.done():
                future.set_exception(error)
            return None

        def invoke() -> None:
            try:
                result = callback()
                state["deferred"] = result
                if hasattr(result, "addCallbacks"):
                    result.addCallbacks(resolve, reject)
                else:
                    resolve(result)
            except BaseException as exc:
                reject(exc)

        self._ensure_bindings().reactor.callFromThread(invoke)
        try:
            return future.result(timeout=timeout)
        except FutureTimeout as exc:
            deferred = state.get("deferred")
            if deferred is not None:
                self._ensure_bindings().reactor.callFromThread(deferred.cancel)
            raise CTraderRequestTimeout(f"{operation} timed out") from exc

    def authenticate(self, config: CTraderConfig, timeout: float) -> None:
        _, _, _, account_id, environment = self._validated_identity(config)
        identity = CTraderSessionIdentity(environment, account_id, str(config.client_id))
        self._rate_limit(environment, historical=False)

        def callback() -> Any:
            connection = self._connection(identity)
            return connection.authenticate(config, timeout)

        self._submit(callback, timeout=timeout, operation="authentication")

    def request(
        self,
        identity: CTraderSessionIdentity,
        request: object,
        *,
        operation: str,
        timeout: float,
        historical: bool,
    ) -> object:
        self._rate_limit(identity.environment, historical=historical)

        def callback() -> Any:
            connection = self._connection(identity)
            expected_name = {
                "symbols_list": "ProtoOASymbolsListRes",
                "symbol_by_id": "ProtoOASymbolByIdRes",
                "trendbars": "ProtoOAGetTrendbarsRes",
                "subscribe_spots": "ProtoOASubscribeSpotsRes",
                "unsubscribe_spots": "ProtoOAUnsubscribeSpotsRes",
            }[operation]
            return connection.send(
                identity,
                request,
                operation=operation,
                expected_name=expected_name,
                timeout=timeout,
            )

        return self._submit(callback, timeout=timeout, operation=operation)

    def subscribe_spots(
        self,
        identity: CTraderSessionIdentity,
        symbol_ids: tuple[int, ...],
        callback: Callable[[object], None],
        timeout: float,
    ) -> str:
        self._rate_limit(identity.environment, historical=False)
        return str(
            self._submit(
                lambda: self._connection(identity).subscribe_spots(
                    identity, symbol_ids, callback, timeout
                ),
                timeout=timeout,
                operation="subscribe_spots",
            )
        )

    def unsubscribe_spots(
        self,
        identity: CTraderSessionIdentity,
        symbol_ids: tuple[int, ...],
        subscription_id: str,
        timeout: float,
    ) -> None:
        self._rate_limit(identity.environment, historical=False)
        self._submit(
            lambda: self._connection(identity).unsubscribe_spots(
                identity, symbol_ids, subscription_id, timeout
            ),
            timeout=timeout,
            operation="unsubscribe_spots",
        )

    def _validated_identity(self, config: CTraderConfig) -> tuple[str, str, str, int, str]:
        try:
            return config.transport_values()
        except ValueError as exc:
            raise CTraderConfigurationError(str(exc)) from None

    def _connection(self, identity: CTraderSessionIdentity) -> _EnvironmentConnection:
        connection = self._connections.get(identity.environment)
        if connection is None:
            connection = _EnvironmentConnection(
                identity.environment,
                identity.client_id,
                self._ensure_bindings(),
            )
            self._connections[identity.environment] = connection
        return connection

    def _rate_limit(self, environment: str, *, historical: bool) -> None:
        self._limiters[(environment, historical)].acquire()

    def release(self, identity: CTraderSessionIdentity) -> None:
        with self._lock:
            count = self._references.get(identity.environment, 0)
            if count <= 1:
                self._references.pop(identity.environment, None)
                self._client_ids.pop(identity.environment, None)
                self._limiters.pop((identity.environment, True), None)
                self._limiters.pop((identity.environment, False), None)
                connection = self._connections.pop(identity.environment, None)
            else:
                self._references[identity.environment] = count - 1
                connection = None
        if connection is not None and self._reactor_started and not self._stopped:
            self._ensure_bindings().reactor.callFromThread(connection.close)

    def shutdown(self) -> None:
        if self._stopped:
            return
        self._stopped = True
        if not self._reactor_started:
            return
        bindings = self._ensure_bindings()

        def close_all() -> None:
            for connection in tuple(self._connections.values()):
                connection.close()
            self._connections.clear()
            bindings.reactor.stop()

        bindings.reactor.callFromThread(close_all)
        if self._reactor_thread is not None:
            self._reactor_thread.join(timeout=5)


class CTraderReadonlyTransport:
    """Synchronous, view-only implementation of the cTrader data protocols."""

    def __init__(
        self,
        config: CTraderConfig,
        *,
        worker: CTraderWorkerProtocol | None = None,
        bindings: SDKBindings | None = None,
        auth_timeout: float = 10.0,
        request_timeout: float = 30.0,
    ) -> None:
        if not isinstance(config, CTraderConfig):
            raise CTraderConfigurationError("cTrader transport requires CTraderConfig")
        for name, value in {
            "auth_timeout": auth_timeout,
            "request_timeout": request_timeout,
        }.items():
            if (
                isinstance(value, bool)
                or not isinstance(value, (int, float))
                or not isfinite(value)
                or value <= 0
            ):
                raise CTraderConfigurationError(f"cTrader {name} must be positive and finite")
        try:
            client_id, _, _, account_id, environment = config.transport_values()
        except ValueError as exc:
            raise CTraderConfigurationError(str(exc)) from None
        self._config = config
        self._identity = CTraderSessionIdentity(environment, account_id, client_id)
        self._worker = worker or CTraderReactorWorker.shared()
        if bindings is not None:
            self._worker.bindings = bindings
        self._bindings = bindings or self._worker.bindings or load_sdk_bindings()
        self._auth_timeout = auth_timeout
        self._request_timeout = request_timeout
        self._authenticated = False
        self._closed = False
        self._worker.acquire(self._identity)

    @property
    def identity(self) -> CTraderSessionIdentity:
        return self._identity

    def _ensure_open(self) -> None:
        if self._closed:
            raise CTraderTransportClosed("cTrader transport is closed")

    def _ensure_authenticated(self) -> None:
        self._ensure_open()
        if not self._authenticated:
            try:
                self._worker.authenticate(self._config, self._auth_timeout)
            except CTraderTransportError:
                raise
            except Exception:
                raise CTraderAuthenticationError("cTrader authentication failed") from None
            self._authenticated = True

    def _request(self, operation: str, request: object, *, historical: bool) -> object:
        self._ensure_authenticated()
        try:
            response = self._worker.request(
                self._identity,
                request,
                operation=operation,
                timeout=self._request_timeout,
                historical=historical,
            )
        except CTraderTransportError:
            raise
        except Exception:
            raise CTraderProtocolError(f"cTrader {operation} failed") from None
        account_id = getattr(response, "ctidTraderAccountId", None)
        if account_id is not None and int(account_id) != self._identity.account_id:
            raise CTraderProtocolError(
                f"cTrader {operation} response account identity did not match the request"
            )
        return response

    def list_symbols(self) -> object:
        request = self._bindings.message("ProtoOASymbolsListReq")(
            ctidTraderAccountId=self._identity.account_id,
            includeArchivedSymbols=False,
        )
        return self._request("symbols_list", request, historical=False)

    def get_symbol(self, symbol_id: int) -> object:
        if isinstance(symbol_id, bool) or not isinstance(symbol_id, int) or symbol_id <= 0:
            raise ValueError("cTrader symbol_id must be a positive integer")
        request = self._bindings.message("ProtoOASymbolByIdReq")(
            ctidTraderAccountId=self._identity.account_id,
            symbolId=[symbol_id],
        )
        return self._request("symbol_by_id", request, historical=False)

    def get_trendbars(
        self,
        symbol_id: int,
        timeframe: Timeframe | str,
        **kwargs: Any,
    ) -> object:
        if isinstance(symbol_id, bool) or not isinstance(symbol_id, int) or symbol_id <= 0:
            raise ValueError("cTrader symbol_id must be a positive integer")
        normalized = coerce_timeframe(timeframe)
        allowed = {"fromTimestamp", "toTimestamp", "count"}
        aliases = {
            "from_timestamp": "fromTimestamp",
            "to_timestamp": "toTimestamp",
        }
        fields: dict[str, Any] = {}
        for name, value in kwargs.items():
            target = aliases.get(name, name)
            if target not in allowed:
                raise ValueError(f"Unsupported cTrader trendbar option: {name}")
            fields[target] = value
        request = self._bindings.message("ProtoOAGetTrendbarsReq")(
            ctidTraderAccountId=self._identity.account_id,
            symbolId=symbol_id,
            period=self._bindings.periods[normalized],
            **fields,
        )
        return self._request("trendbars", request, historical=True)

    def subscribe_spots(
        self,
        symbol_ids: tuple[int, ...],
        callback: Callable[[object], None],
    ) -> CTraderSpotSubscription:
        self._ensure_authenticated()
        if not callable(callback):
            raise TypeError("cTrader spot subscription callback must be callable")
        if not symbol_ids or any(
            isinstance(item, bool) or not isinstance(item, int) or item <= 0 for item in symbol_ids
        ):
            raise ValueError("cTrader spot subscription requires positive symbol IDs")
        if len(set(symbol_ids)) != len(symbol_ids):
            raise ValueError("cTrader spot subscription symbol IDs must be unique")
        subscription_id = self._worker.subscribe_spots(
            self._identity,
            symbol_ids,
            callback,
            self._request_timeout,
        )
        return CTraderSpotSubscription(
            self._worker,
            self._identity,
            symbol_ids,
            subscription_id,
            self._request_timeout,
        )

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._worker.release(self._identity)

    def __enter__(self) -> CTraderReadonlyTransport:
        self._ensure_open()
        return self

    def __exit__(self, _exc_type: object, _exc: object, _tb: object) -> None:
        self.close()


class CTraderSpotSubscription:
    """Closeable handle for one account-bound read-only spot subscription."""

    def __init__(
        self,
        worker: CTraderWorkerProtocol,
        identity: CTraderSessionIdentity,
        symbol_ids: tuple[int, ...],
        subscription_id: str,
        timeout: float,
    ) -> None:
        self._worker = worker
        self._identity = identity
        self._symbol_ids = symbol_ids
        self._subscription_id = subscription_id
        self._timeout = timeout
        self._closed = False

    def close(self) -> None:
        if not self._closed:
            self._closed = True
            self._worker.unsubscribe_spots(
                self._identity,
                self._symbol_ids,
                self._subscription_id,
                self._timeout,
            )

    def __enter__(self) -> CTraderSpotSubscription:
        return self

    def __exit__(self, _exc_type: object, _exc: object, _tb: object) -> None:
        self.close()


__all__ = [
    "CTraderAuthenticationError",
    "CTraderConfigurationError",
    "CTraderConnectionError",
    "CTraderProtocolError",
    "CTraderRateLimitError",
    "CTraderReadonlyTransport",
    "CTraderReactorWorker",
    "CTraderRequestTimeout",
    "CTraderSessionIdentity",
    "CTraderSpotSubscription",
    "CTraderTransportClosed",
    "CTraderTransportError",
    "SDKBindings",
    "load_sdk_bindings",
]
