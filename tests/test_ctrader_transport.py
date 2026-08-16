from types import SimpleNamespace

import pytest

from tradingagents.dataflows.ctrader.config import CTraderConfig
from tradingagents.dataflows.ctrader.models import Timeframe
from tradingagents.dataflows.ctrader.transport import (
    CTraderAuthenticationError,
    CTraderConfigurationError,
    CTraderConnectionError,
    CTraderReactorWorker,
    CTraderReadonlyTransport,
    CTraderRequestTimeout,
    CTraderSessionIdentity,
    CTraderTransportClosed,
    CTraderTransportError,
    _EnvironmentConnection,
    _RateLimiter,
    load_sdk_bindings,
)


def _config(**overrides):
    values = {
        "client_id": "client",
        "client_secret": "secret",
        "access_token": "access",
        "account_id": "1001",
        "environment": "demo",
    }
    values.update(overrides)
    return CTraderConfig(**values)


class FakeMessage:
    payloadType = 0

    def __init__(self, **values):
        self._present = set(values)
        for name, value in values.items():
            setattr(self, name, value)

    def HasField(self, name):
        return name in self._present


def _message_types():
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
    return {name: type(name, (FakeMessage,), {}) for name in names}


class FakeBindings:
    def __init__(self, defer_module=None, client_class=None, loop_class=None):
        self.messages = _message_types()
        self.periods = {
            Timeframe.M1: 1,
            Timeframe.M5: 5,
            Timeframe.M15: 7,
            Timeframe.H1: 9,
            Timeframe.H4: 10,
            Timeframe.D1: 12,
        }
        self.scope_view = 0
        self.scope_trade = 1
        self.rate_limit_error_codes = frozenset({"REQUEST_FREQUENCY_EXCEEDED"})
        self.protobuf = SimpleNamespace(extract=lambda response: response)
        self.defer = defer_module
        self.Client = client_class or object
        self.EndPoints = SimpleNamespace(
            PROTOBUF_DEMO_HOST="demo.ctraderapi.com",
            PROTOBUF_LIVE_HOST="live.ctraderapi.com",
            PROTOBUF_PORT=5035,
        )
        self.TcpProtocol = object
        self.LoopingCall = loop_class or FakeLoopingCall
        self.stop_client_service = lambda client: client.stopService()

    def message(self, name):
        return self.messages[name]


class FakeWorker:
    def __init__(self, bindings=None, responses=None, error=None):
        self.bindings = bindings or FakeBindings()
        self.responses = responses or {}
        self.error = error
        self.acquired = []
        self.authenticated = []
        self.requests = []
        self.released = []
        self.subscriptions = []
        self.unsubscriptions = []

    def acquire(self, identity):
        self.acquired.append(identity)

    def authenticate(self, config, timeout):
        self.authenticated.append((config, timeout))
        if self.error is not None:
            raise self.error

    def request(self, identity, request, *, operation, timeout, historical):
        self.requests.append((identity, request, operation, timeout, historical))
        if self.error is not None:
            raise self.error
        response = self.responses.get(operation)
        if callable(response):
            return response(request)
        return response or FakeMessage(ctidTraderAccountId=identity.account_id)

    def release(self, identity):
        self.released.append(identity)

    def subscribe_spots(self, identity, symbol_ids, callback, timeout):
        self.subscriptions.append((identity, symbol_ids, callback, timeout))
        return "subscription-id"

    def unsubscribe_spots(self, identity, symbol_ids, subscription_id, timeout):
        self.unsubscriptions.append((identity, symbol_ids, subscription_id, timeout))


class FakeLoopingCall:
    instances = []

    def __init__(self, callback):
        self.callback = callback
        self.running = False
        self.starts = []
        self.stops = 0
        self.instances.append(self)

    def start(self, interval, now=False):
        self.running = True
        self.starts.append((interval, now))

    def stop(self):
        self.running = False
        self.stops += 1


class FakeClient:
    def __init__(self, *args, **kwargs):
        self.args = args
        self.kwargs = kwargs
        self.connected_callback = None
        self.disconnected_callback = None
        self.message_callback = None
        self.started = False
        self.stopped = False

    def setConnectedCallback(self, callback):
        self.connected_callback = callback

    def setDisconnectedCallback(self, callback):
        self.disconnected_callback = callback

    def setMessageReceivedCallback(self, callback):
        self.message_callback = callback

    def startService(self):
        self.started = True

    def stopService(self):
        self.stopped = True


def _account(account_id=1001, is_live=False):
    return FakeMessage(ctidTraderAccountId=account_id, isLive=is_live)


def _account_list(*accounts, scope=0, message_type=FakeMessage):
    return message_type(permissionScope=scope, ctidTraderAccount=list(accounts))


def _auth_bindings():
    defer = pytest.importorskip("twisted.internet.defer")
    return FakeBindings(defer_module=defer)


def _settled(deferred):
    values = []
    failures = []
    deferred.addCallbacks(values.append, failures.append)
    assert not failures, failures
    assert values == [None]


def test_config_requires_transport_fields_and_valid_account_id():
    for field in ("client_id", "client_secret", "access_token", "account_id", "environment"):
        values = dict(_config().__dict__)
        values[field] = None
        with pytest.raises(CTraderConfigurationError):
            CTraderReadonlyTransport(CTraderConfig(**values), worker=FakeWorker())

    with pytest.raises(CTraderConfigurationError, match="integer"):
        CTraderReadonlyTransport(_config(account_id="not-an-int"), worker=FakeWorker())

    for environment in ("DEMO", "Live", " demo", "live "):
        with pytest.raises(CTraderConfigurationError, match="exactly"):
            CTraderReadonlyTransport(_config(environment=environment), worker=FakeWorker())

    for field in ("client_id", "client_secret", "access_token"):
        with pytest.raises(CTraderConfigurationError, match="Missing required"):
            CTraderReadonlyTransport(_config(**{field: "   "}), worker=FakeWorker())


@pytest.mark.parametrize("timeout", [0, -1, float("inf"), float("nan"), True])
def test_transport_requires_positive_finite_timeouts(timeout):
    with pytest.raises(CTraderConfigurationError, match="positive and finite"):
        CTraderReadonlyTransport(
            _config(),
            worker=FakeWorker(),
            auth_timeout=timeout,
        )


def test_session_identity_rejects_invalid_environment_account_and_client():
    with pytest.raises(CTraderConfigurationError, match="environment"):
        CTraderSessionIdentity("staging", 1001, "client")
    with pytest.raises(CTraderConfigurationError, match="account_id"):
        CTraderSessionIdentity("demo", 0, "client")
    with pytest.raises(CTraderConfigurationError, match="client_id"):
        CTraderSessionIdentity("demo", 1001, " ")


def test_config_repr_redacts_all_secret_values():
    config = _config(
        client_secret="client-secret-value",
        access_token="access-token-value",
        refresh_token="refresh-token-value",
    )
    rendered = repr(config)
    assert "client-secret-value" not in rendered
    assert "access-token-value" not in rendered
    assert "refresh-token-value" not in rendered
    assert "<redacted>" in rendered
    assert str(config) == rendered


@pytest.mark.parametrize(
    ("environment", "expected"),
    [("demo", "demo.ctraderapi.com"), ("live", "live.ctraderapi.com")],
)
def test_environment_endpoint_selection(environment, expected):
    bindings = FakeBindings(client_class=FakeClient)
    connection = _EnvironmentConnection(environment, "client", bindings)
    connection._ensure_client()
    assert connection.client.args[:2] == (expected, 5035)
    assert connection.client.started


def test_worker_reuses_environment_connection_identity_slot():
    worker = CTraderReactorWorker(bindings=FakeBindings())
    demo_one = CTraderSessionIdentity("demo", 1001, "client")
    demo_two = CTraderSessionIdentity("demo", 1002, "client")
    live = CTraderSessionIdentity("live", 1001, "client")

    worker.acquire(demo_one)
    worker.acquire(demo_two)
    worker.acquire(live)

    assert worker.connection_count == 2
    assert worker.reference_count == 3
    with pytest.raises(CTraderConfigurationError):
        worker.acquire(CTraderSessionIdentity("demo", 1003, "other-client"))

    worker.release(demo_one)
    worker.release(demo_two)
    worker.release(live)
    assert worker.reference_count == 0


def test_shared_worker_is_process_singleton():
    assert CTraderReactorWorker.shared() is CTraderReactorWorker.shared()


def test_application_account_list_and_account_auth_sequence():
    bindings = _auth_bindings()
    responses = [
        bindings.message("ProtoOAApplicationAuthRes")(),
        _account_list(
            _account(),
            message_type=bindings.message("ProtoOAGetAccountListByAccessTokenRes"),
        ),
        bindings.message("ProtoOAAccountAuthRes")(ctidTraderAccountId=1001),
    ]

    class Client(FakeClient):
        def __init__(self, *args, **kwargs):
            super().__init__(*args, **kwargs)
            self.requests = []

        def send(self, request, **kwargs):
            self.requests.append((request, kwargs))
            return bindings.defer.succeed(responses.pop(0))

    connection = _EnvironmentConnection("demo", "client", bindings)
    connection.client = Client()
    connection.connected = True
    _settled(connection.authenticate(_config(), 10))

    assert [type(item[0]).__name__ for item in connection.client.requests] == [
        "ProtoOAApplicationAuthReq",
        "ProtoOAGetAccountListByAccessTokenReq",
        "ProtoOAAccountAuthReq",
    ]
    assert connection.client.requests[0][0].clientId == "client"
    assert connection.client.requests[1][0].accessToken == "access"
    assert connection.client.requests[2][0].ctidTraderAccountId == 1001


@pytest.mark.parametrize("scope", [1, 2])
def test_non_view_account_scope_fails_closed(scope):
    bindings = _auth_bindings()
    responses = [
        bindings.message("ProtoOAApplicationAuthRes")(),
        _account_list(
            _account(),
            scope=scope,
            message_type=bindings.message("ProtoOAGetAccountListByAccessTokenRes"),
        ),
    ]

    class Client(FakeClient):
        def send(self, request, **kwargs):
            return bindings.defer.succeed(responses.pop(0))

    connection = _EnvironmentConnection("demo", "client", bindings)
    connection.client = Client()
    connection.connected = True
    deferred = connection.authenticate(_config(), 10)
    failures = []
    deferred.addErrback(failures.append)
    assert failures
    assert isinstance(failures[0].value, CTraderAuthenticationError)
    assert "view-only" in str(failures[0].value)


def test_account_list_requires_matching_account_and_environment():
    bindings = _auth_bindings()
    with pytest.raises(CTraderAuthenticationError, match="not found"):
        _EnvironmentConnection("demo", "client", bindings)._validate_account_list(
            _account_list(_account(1002)), 1001
        )
    with pytest.raises(CTraderAuthenticationError, match="environment"):
        _EnvironmentConnection("demo", "client", bindings)._validate_account_list(
            _account_list(_account(1001, is_live=True)), 1001
        )


@pytest.mark.parametrize(
    ("timeframe", "period"),
    [
        (Timeframe.M1, 1),
        (Timeframe.M5, 5),
        (Timeframe.M15, 7),
        (Timeframe.H1, 9),
        (Timeframe.H4, 10),
        (Timeframe.D1, 12),
    ],
)
def test_historical_request_maps_all_timeframes_and_supported_fields(timeframe, period):
    worker = FakeWorker()
    transport = CTraderReadonlyTransport(
        _config(),
        worker=worker,
        bindings=worker.bindings,
    )
    transport.get_trendbars(
        7,
        timeframe,
        fromTimestamp=100,
        toTimestamp=200,
        count=50,
    )
    request = worker.requests[-1][1]
    assert request.period == period
    assert request.symbolId == 7
    assert request.fromTimestamp == 100
    assert request.toTimestamp == 200
    assert request.count == 50
    assert worker.requests[-1][-1] is True


def test_symbol_operations_are_read_only_and_account_bound():
    worker = FakeWorker()
    transport = CTraderReadonlyTransport(
        _config(),
        worker=worker,
        bindings=worker.bindings,
    )
    transport.list_symbols()
    transport.get_symbol(7)
    assert worker.requests[0][1].ctidTraderAccountId == 1001
    assert worker.requests[1][1].symbolId == [7]
    assert all(item[-1] is False for item in worker.requests)
    assert {name for name in dir(transport) if not name.startswith("_")} <= {
        "close",
        "get_symbol",
        "get_trendbars",
        "identity",
        "list_symbols",
        "subscribe_spots",
    }


def test_spot_subscription_is_account_bound_and_closeable():
    worker = FakeWorker()
    transport = CTraderReadonlyTransport(
        _config(),
        worker=worker,
        bindings=worker.bindings,
    )
    received = []

    subscription = transport.subscribe_spots((7, 8), received.append)
    subscription.close()
    subscription.close()

    assert worker.subscriptions[0][0] == transport.identity
    assert worker.subscriptions[0][1] == (7, 8)
    assert worker.unsubscriptions == [(transport.identity, (7, 8), "subscription-id", 30.0)]


def test_spot_events_are_isolated_by_account_and_symbol():
    bindings = FakeBindings(client_class=FakeClient)
    connection = _EnvironmentConnection("demo", "client", bindings)
    connection._ensure_client()
    received = []
    identity = CTraderSessionIdentity("demo", 1001, "client")
    connection._spot_subscribers["one"] = (identity, frozenset({7}), received.append)
    spot_type = bindings.message("ProtoOASpotEvent")

    connection._message_received(None, spot_type(ctidTraderAccountId=1001, symbolId=7))
    connection._message_received(None, spot_type(ctidTraderAccountId=1002, symbolId=7))
    connection._message_received(None, spot_type(ctidTraderAccountId=1001, symbolId=8))

    assert [(item.ctidTraderAccountId, item.symbolId) for item in received] == [(1001, 7)]


def test_no_trading_api_or_message_surface_exists():
    worker = FakeWorker()
    transport = CTraderReadonlyTransport(_config(), worker=worker, bindings=worker.bindings)
    forbidden = ("order", "position", "execution", "trade")

    assert not any(token in name.casefold() for name in dir(transport) for token in forbidden)
    assert not any(
        token in name.casefold() for name in worker.bindings.messages for token in forbidden
    )


def test_response_account_identity_mismatch_is_rejected():
    worker = FakeWorker(responses={"symbols_list": FakeMessage(ctidTraderAccountId=9999)})
    transport = CTraderReadonlyTransport(
        _config(),
        worker=worker,
        bindings=worker.bindings,
    )
    with pytest.raises(CTraderTransportError, match="account identity"):
        transport.list_symbols()


@pytest.mark.parametrize(
    "error", [CTraderRequestTimeout("timeout"), CTraderConnectionError("closed")]
)
def test_typed_worker_failures_are_preserved(error):
    worker = FakeWorker(error=error)
    transport = CTraderReadonlyTransport(
        _config(),
        worker=worker,
        bindings=worker.bindings,
    )
    with pytest.raises(type(error)):
        transport.list_symbols()


def test_close_is_deterministic_and_idempotent():
    worker = FakeWorker()
    transport = CTraderReadonlyTransport(_config(), worker=worker, bindings=worker.bindings)
    transport.close()
    transport.close()
    assert worker.released == [transport.identity]
    with pytest.raises(CTraderTransportClosed):
        transport.list_symbols()


def test_rate_limiters_bound_historical_and_non_historical_cadence():
    now = [0.0]
    sleeps = []

    def clock():
        return now[0]

    def sleeper(delay):
        sleeps.append(delay)
        now[0] += delay

    historical = _RateLimiter(5, clock=clock, sleeper=sleeper)
    non_historical = _RateLimiter(50, clock=clock, sleeper=sleeper)
    for _ in range(6):
        historical.acquire()
    historical_sleeps = len(sleeps)
    for _ in range(51):
        non_historical.acquire()
    assert historical_sleeps == 5
    assert len(sleeps) > historical_sleeps


def test_heartbeat_loop_starts_once_and_stops_on_close():
    FakeLoopingCall.instances.clear()
    bindings = FakeBindings(loop_class=FakeLoopingCall)
    connection = _EnvironmentConnection("demo", "client", bindings)
    connection.connected = True
    connection.protocol = SimpleNamespace(heartbeat=lambda: None)
    connection._start_heartbeat()
    connection._start_heartbeat()
    assert len(FakeLoopingCall.instances) == 1
    assert FakeLoopingCall.instances[0].starts == [(10, False)]
    connection._stop_heartbeat()
    assert FakeLoopingCall.instances[0].stops == 1


def test_disconnect_stops_service_and_cancels_heartbeat():
    FakeLoopingCall.instances.clear()
    bindings = FakeBindings(client_class=FakeClient, loop_class=FakeLoopingCall)
    connection = _EnvironmentConnection("demo", "client", bindings)
    connection._ensure_client()
    connection.connected = True
    connection.protocol = SimpleNamespace(heartbeat=lambda: None)
    connection._start_heartbeat()

    connection._disconnected(connection.client, object())

    assert connection.client.stopped
    assert not connection.connected
    assert connection.heartbeat_loop is None
    assert FakeLoopingCall.instances[0].stops == 1


def test_real_sdk_bindings_match_installed_official_package():
    pytest.importorskip("ctrader_open_api")
    pytest.importorskip("twisted")
    bindings = load_sdk_bindings()
    assert bindings.periods[Timeframe.M1] == 1
    assert bindings.periods[Timeframe.M5] == 5
    assert bindings.periods[Timeframe.M15] == 7
    assert bindings.periods[Timeframe.H1] == 9
    assert bindings.periods[Timeframe.H4] == 10
    assert bindings.periods[Timeframe.D1] == 12
    assert bindings.scope_view == 0
    assert bindings.scope_trade == 1
