"""Symbol discovery and full metadata lookup abstractions."""

from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any, Protocol, runtime_checkable

from .models import InstrumentMetadata, LightSymbol


@runtime_checkable
class SymbolTransport(Protocol):
    def list_symbols(self) -> Iterable[LightSymbol | Mapping[str, Any]]: ...

    def get_symbol(self, symbol_id: int) -> InstrumentMetadata | Mapping[str, Any]: ...


@runtime_checkable
class SymbolMetadataProvider(Protocol):
    def find(self, name: str) -> LightSymbol: ...

    def metadata_for(self, symbol: str | int) -> InstrumentMetadata: ...


def _value(payload: object, *names: str, default: Any = None) -> Any:
    if isinstance(payload, Mapping):
        for name in names:
            if name in payload:
                return payload[name]
    for name in names:
        if hasattr(payload, name):
            return getattr(payload, name)
    return default


def _light_symbol(payload: LightSymbol | Mapping[str, Any] | object) -> LightSymbol:
    if isinstance(payload, LightSymbol):
        return payload
    symbol_id = _value(payload, "symbol_id", "symbolId", "id")
    name = _value(payload, "name", "symbolName")
    if symbol_id is None or name is None:
        raise ValueError(f"Invalid light symbol payload: {payload!r}")
    return LightSymbol(symbol_id=int(symbol_id), name=str(name))


def _metadata(
    payload: InstrumentMetadata | Mapping[str, Any] | object,
    light: LightSymbol,
) -> InstrumentMetadata:
    if isinstance(payload, InstrumentMetadata):
        _validate_digits(payload.digits)
        return payload
    wrapped = _value(payload, "symbol")
    if wrapped is not None:
        if isinstance(wrapped, Mapping):
            payload = wrapped
        else:
            candidates = list(wrapped)
            payload = next(
                (
                    item
                    for item in candidates
                    if _value(item, "symbol_id", "symbolId", "id") == light.symbol_id
                ),
                candidates[0] if candidates else payload,
            )
    symbol_id = _value(payload, "symbol_id", "symbolId", "id", default=light.symbol_id)
    name = _value(payload, "name", "symbolName", default=light.name)
    digits = _value(payload, "digits")
    if symbol_id is None or name is None:
        raise ValueError(f"Invalid full symbol payload: {payload!r}")
    _validate_digits(digits)
    return InstrumentMetadata(
        symbol_id=int(symbol_id),
        name=str(name),
        digits=int(digits),
        pip_position=_value(payload, "pip_position", "pipPosition"),
        description=_value(payload, "description"),
        base_asset=_value(payload, "base_asset", "baseAsset"),
        quote_asset=_value(payload, "quote_asset", "quoteAsset"),
        min_volume=_value(payload, "min_volume", "minVolume"),
        max_volume=_value(payload, "max_volume", "maxVolume"),
        volume_step=_value(payload, "volume_step", "volumeStep", "stepVolume"),
    )


def _validate_digits(digits: object) -> None:
    if isinstance(digits, bool) or not isinstance(digits, int) or digits < 0:
        raise ValueError(
            f"Full symbol metadata requires a valid non-negative integer digits, got {digits!r}"
        )


class SymbolDirectory(SymbolMetadataProvider):
    """Resolve broker-visible names to light symbols and isolated full metadata."""

    def __init__(self, transport: SymbolTransport):
        self._transport = transport
        self._light_symbols: dict[int, LightSymbol] = {}
        self._metadata: dict[int, InstrumentMetadata] = {}

    def discover(self, *, refresh: bool = False) -> tuple[LightSymbol, ...]:
        if not self._light_symbols or refresh:
            response = self._transport.list_symbols()
            if isinstance(response, Mapping):
                response = response.get("symbols", response.get("symbol", ()))
            else:
                response = _value(response, "symbols", "symbol", default=response)
            self._light_symbols = {
                symbol.symbol_id: symbol for symbol in (_light_symbol(item) for item in response)
            }
            if refresh:
                self._metadata.clear()
        return tuple(self._light_symbols.values())

    def find(self, name: str) -> LightSymbol:
        wanted = str(name).strip().casefold()
        for symbol in self.discover():
            if symbol.name.casefold() == wanted:
                return symbol
        raise KeyError(f"Unknown broker symbol: {name}")

    def metadata_for(self, symbol: str | int) -> InstrumentMetadata:
        light = (
            next((item for item in self.discover() if item.symbol_id == symbol), None)
            if isinstance(symbol, int)
            else self.find(symbol)
        )
        if light is None:
            raise KeyError(f"Unknown broker symbol id: {symbol}")
        if light.symbol_id not in self._metadata:
            self._metadata[light.symbol_id] = _metadata(
                self._transport.get_symbol(light.symbol_id),
                light,
            )
        return self._metadata[light.symbol_id]

    def clear(self) -> None:
        self._light_symbols.clear()
        self._metadata.clear()
