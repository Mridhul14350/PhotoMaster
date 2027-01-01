"""Windows printer enumeration using driver-reported DeviceCapabilities."""

import os
import base64
import copy
import io
import json
import math
import re
import xml.etree.ElementTree as ElementTree
from collections.abc import Callable

from ..errors import AgentError
from ..models import (
    BorderlessExpansionOption,
    ColorOwner,
    ColorModeCapability,
    FitMode,
    HighSpeedCapability,
    PaperSizeOption,
    PrintOption,
    PrintSettings,
    PrinterCapabilities,
    PrinterSummary,
    RenderingIntent,
)
from .base import PrinterAdapter


_PRINT_SCHEMA_FRAMEWORK = (
    "http://schemas.microsoft.com/windows/2003/08/printing/printschemaframework"
)
_PRINT_SCHEMA_KEYWORDS = (
    "http://schemas.microsoft.com/windows/2003/08/printing/printschemakeywords"
)
_PRINT_TICKET_SCOPE_JOB = 2
_EXPANSION_AMOUNT = re.compile(r"^\s*(\d+(?:\.\d+)?)\s*mm\s*$", re.IGNORECASE)
_PAGE_OUTPUT_COLOR = (_PRINT_SCHEMA_KEYWORDS, "PageOutputColor")


def _driver_copy_limit(
    api,
    constants,
    printer_name: str,
    port_name: str | None,
    devmode,
) -> int | None:
    getter = getattr(api, "DeviceCapabilities", None)
    capability = getattr(constants, "DC_COPIES", None)
    if not callable(getter) or capability is None or not port_name:
        return None
    try:
        value = getter(printer_name, port_name, capability, None, devmode)
    except Exception:
        return None
    if isinstance(value, bool) or not isinstance(value, int) or value < 1:
        return None
    return value


def _query_print_capabilities_xml(
    printer_name: str,
    context_devmode=None,
) -> bytes | None:
    """Query capabilities for the current job settings without changing defaults."""
    if os.name != "nt":
        return None
    context_ticket = (
        _devmode_to_print_ticket_xml(printer_name, context_devmode)
        if context_devmode is not None
        else None
    )
    if context_devmode is not None and context_ticket is None:
        return None
    state = None
    streams = []
    try:
        state = _with_print_ticket_provider(printer_name)
        ctypes, wintypes, ole32, prntvpt, kernel32, _, provider = state
        context_stream = (
            _new_stream(context_ticket, ole32, kernel32, ctypes, wintypes)
            if context_ticket is not None
            else None
        )
        output_stream = _new_stream(None, ole32, kernel32, ctypes, wintypes)
        if context_stream is not None:
            streams.append(context_stream)
        streams.append(output_stream)
        get_capabilities = prntvpt.PTGetPrintCapabilities
        get_capabilities.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
        ]
        get_capabilities.restype = ctypes.c_long
        if get_capabilities(provider, context_stream, output_stream, None) < 0:
            return None
        return _stream_bytes(output_stream, ole32, kernel32, ctypes, wintypes)
    except Exception:
        return None
    finally:
        if state is not None:
            for stream in streams:
                _release_com_object(stream, state[1])
            _close_print_ticket_provider(state)


def _local_name(value: str) -> str:
    return value.rsplit("}", 1)[-1].rsplit(":", 1)[-1]


def _xml_namespaces(xml: bytes | str) -> dict[str, str]:
    try:
        source = xml.encode("utf-8") if isinstance(xml, str) else xml
        return {
            prefix or "": uri
            for _, (prefix, uri) in ElementTree.iterparse(
                io.BytesIO(source),
                events=("start-ns",),
            )
        }
    except (ElementTree.ParseError, TypeError, ValueError):
        return {}


def _schema_name(value: str, namespaces: dict[str, str]) -> tuple[str, str] | None:
    if ":" not in value:
        return None
    prefix, local = value.split(":", 1)
    uri = namespaces.get(prefix)
    return (uri, local) if uri and local else None


def _encode_ticket_option(feature: tuple[str, str], option: tuple[str, str]) -> str:
    payload = json.dumps([feature, option], separators=(",", ":"), ensure_ascii=False).encode("utf-8")
    return "pt:" + base64.urlsafe_b64encode(payload).decode("ascii").rstrip("=")


def _decode_ticket_option(value: str) -> tuple[tuple[str, str], tuple[str, str]] | None:
    if not isinstance(value, str) or not value.startswith("pt:"):
        return None
    encoded = value[3:]
    try:
        payload = base64.urlsafe_b64decode(encoded + "=" * (-len(encoded) % 4))
        feature, option = json.loads(payload.decode("utf-8"))
        if (
            isinstance(feature, list)
            and len(feature) == 2
            and all(isinstance(part, str) and part for part in feature)
            and isinstance(option, list)
            and len(option) == 2
            and all(isinstance(part, str) and part for part in option)
        ):
            return (tuple(feature), tuple(option))
    except (ValueError, TypeError, UnicodeDecodeError):
        pass
    return None


def _property_text(option: ElementTree.Element, name: str, namespaces: dict[str, str]) -> str | None:
    for property_node in option.iter():
        if _local_name(property_node.tag) not in ("Property", "ScoredProperty"):
            continue
        if _local_name(property_node.attrib.get("name", "")) != name:
            continue
        value_node = next(
            (child for child in property_node if _local_name(child.tag) == "Value"),
            None,
        )
        if value_node is not None and value_node.text:
            return value_node.text.strip()
    return None


def _expansion_amount_mm(option: ElementTree.Element, namespaces: dict[str, str]) -> float | None:
    for property_node in option.iter():
        if _local_name(property_node.tag) not in ("Property", "ScoredProperty"):
            continue
        property_name = property_node.attrib.get("name", "")
        if not any(token in _local_name(property_name).lower() for token in ("amount", "expansion")):
            continue
        value_node = next(
            (child for child in property_node if _local_name(child.tag) == "Value"),
            None,
        )
        if value_node is None or value_node.text is None:
            continue
        match = _EXPANSION_AMOUNT.fullmatch(value_node.text)
        if match is None:
            continue
        amount = float(match.group(1))
        if math.isfinite(amount) and amount > 0:
            return amount
    return None


def _feature_option(
    root: ElementTree.Element,
    feature_name: tuple[str, str],
    option_name: tuple[str, str],
    namespaces: dict[str, str],
) -> bool:
    for feature in root.iter():
        if (
            _local_name(feature.tag) != "Feature"
            or _schema_name(feature.attrib.get("name", ""), namespaces) != feature_name
        ):
            continue
        return any(
            _local_name(option.tag) == "Option"
            and _schema_name(option.attrib.get("name", ""), namespaces) == option_name
            for option in feature
        )
    return False


def _borderless_capability_data(
    capabilities_xml: bytes | str | None,
    default_ticket_xml: bytes | str | None = None,
) -> tuple[bool, list[BorderlessExpansionOption], str | None, bool]:
    if not capabilities_xml:
        return False, [], None, False
    try:
        root = ElementTree.fromstring(capabilities_xml)
    except (ElementTree.ParseError, TypeError, ValueError):
        return False, [], None, False

    namespaces = _xml_namespaces(capabilities_xml)
    borderless_feature = (_PRINT_SCHEMA_KEYWORDS, "PageBorderless")
    borderless_option = (_PRINT_SCHEMA_KEYWORDS, "Borderless")
    supports_borderless = _feature_option(
        root,
        borderless_feature,
        borderless_option,
        namespaces,
    )
    options: list[BorderlessExpansionOption] = []
    for feature in root.iter():
        if _local_name(feature.tag) != "Feature":
            continue
        feature_name = _schema_name(feature.attrib.get("name", ""), namespaces)
        if feature_name is None or not (
            "borderless" in feature_name[1].lower()
            and "expansion" in feature_name[1].lower()
        ):
            continue
        for option in feature:
            if _local_name(option.tag) != "Option":
                continue
            option_name = _schema_name(option.attrib.get("name", ""), namespaces)
            if option_name is None:
                continue
            label = _property_text(option, "DisplayName", namespaces) or option_name[1]
            options.append(
                BorderlessExpansionOption(
                    id=_encode_ticket_option(feature_name, option_name),
                    label=label,
                    amount_mm=_expansion_amount_mm(option, namespaces),
                )
            )

    default_expansion_id = None
    borderless_default = False
    if default_ticket_xml:
        try:
            ticket_root = ElementTree.fromstring(default_ticket_xml)
            ticket_namespaces = _xml_namespaces(default_ticket_xml)
            borderless_default = _feature_option(
                ticket_root,
                borderless_feature,
                borderless_option,
                ticket_namespaces,
            )
            for feature in ticket_root.iter():
                if _local_name(feature.tag) != "Feature":
                    continue
                feature_name = _schema_name(
                    feature.attrib.get("name", ""),
                    ticket_namespaces,
                )
                if feature_name is None:
                    continue
                for option in feature:
                    if _local_name(option.tag) != "Option":
                        continue
                    option_name = _schema_name(
                        option.attrib.get("name", ""),
                        ticket_namespaces,
                    )
                    if option_name is None:
                        continue
                    candidate = _encode_ticket_option(feature_name, option_name)
                    if candidate in {item.id for item in options}:
                        default_expansion_id = candidate
                        break
                if default_expansion_id is not None:
                    break
        except (ElementTree.ParseError, TypeError, ValueError):
            pass

    return supports_borderless, options, default_expansion_id, borderless_default


def _high_speed_capability_data(
    capabilities_xml: bytes | str | None,
    default_ticket_xml: bytes | str | None,
) -> HighSpeedCapability | None:
    if not capabilities_xml or not default_ticket_xml:
        return None
    try:
        capabilities_root = ElementTree.fromstring(capabilities_xml)
        default_root = ElementTree.fromstring(default_ticket_xml)
    except (ElementTree.ParseError, TypeError, ValueError):
        return None

    capabilities_namespaces = _xml_namespaces(capabilities_xml)
    default_namespaces = _xml_namespaces(default_ticket_xml)

    def token(value: str) -> str:
        return re.sub(r"[^a-z0-9]", "", value.lower())

    enabled_tokens = {
        "on",
        "true",
        "enabled",
        "enable",
        "yes",
        "bidirectional",
        "highspeed",
    }
    disabled_tokens = {
        "off",
        "false",
        "disabled",
        "disable",
        "no",
        "unidirectional",
        "normal",
        "normalspeed",
    }
    candidates = []
    for feature in capabilities_root.iter():
        if _local_name(feature.tag) != "Feature":
            continue
        feature_name = _schema_name(feature.attrib.get("name", ""), capabilities_namespaces)
        if feature_name is None:
            continue
        display_name = _property_text(feature, "DisplayName", capabilities_namespaces) or ""
        feature_tokens = (token(feature_name[1]), token(display_name))
        if not any("highspeed" in value or "bidirectional" in value for value in feature_tokens):
            continue

        mapped_options: dict[bool, str] = {}
        ambiguous = False
        for option in feature:
            if _local_name(option.tag) != "Option":
                continue
            option_name = _schema_name(option.attrib.get("name", ""), capabilities_namespaces)
            if option_name is None:
                continue
            option_label = _property_text(option, "DisplayName", capabilities_namespaces) or ""
            option_tokens = {token(option_name[1]), token(option_label)}
            values = set()
            for value in option_tokens:
                if value in enabled_tokens:
                    values.add(True)
                if value in disabled_tokens:
                    values.add(False)
            if len(values) > 1:
                ambiguous = True
                break
            if values:
                enabled = values.pop()
                if enabled in mapped_options:
                    ambiguous = True
                    break
                mapped_options[enabled] = _encode_ticket_option(feature_name, option_name)
        if not ambiguous and len(mapped_options) == 2:
            candidates.append((feature_name, mapped_options))
    if len(candidates) != 1:
        return None

    feature_name, options = candidates[0]
    default_option = None
    for feature in default_root.iter():
        if (
            _local_name(feature.tag) != "Feature"
            or _schema_name(feature.attrib.get("name", ""), default_namespaces) != feature_name
        ):
            continue
        for option in feature:
            if _local_name(option.tag) != "Option":
                continue
            option_name = _schema_name(option.attrib.get("name", ""), default_namespaces)
            if option_name is not None:
                default_option = _encode_ticket_option(feature_name, option_name)
                break
        break
    default_enabled = next(
        (enabled for enabled, option_id in options.items() if option_id == default_option),
        None,
    )
    if default_enabled is None:
        return None
    return HighSpeedCapability(
        enabled_option_id=options[True],
        disabled_option_id=options[False],
        default_enabled=default_enabled,
    )


def _color_mode_capability_data(
    capabilities_xml: bytes | str | None,
    default_ticket_xml: bytes | str | None,
) -> ColorModeCapability | None:
    if not capabilities_xml:
        return None
    try:
        capabilities_root = ElementTree.fromstring(capabilities_xml)
    except (ElementTree.ParseError, TypeError, ValueError):
        return None

    capabilities_namespaces = _xml_namespaces(capabilities_xml)
    features = [
        feature
        for feature in capabilities_root.iter()
        if _local_name(feature.tag) == "Feature"
        and _schema_name(feature.attrib.get("name", ""), capabilities_namespaces)
        == _PAGE_OUTPUT_COLOR
    ]
    if len(features) != 1:
        return None

    modes = []
    for option in features[0]:
        if _local_name(option.tag) != "Option":
            continue
        option_name = _schema_name(option.attrib.get("name", ""), capabilities_namespaces)
        if option_name is None or option_name[0] != _PRINT_SCHEMA_KEYWORDS:
            continue
        semantic_label = {
            "color": "Color",
            "grayscale": "Black and white",
            "monochrome": "Black and white",
        }.get(option_name[1].lower())
        if semantic_label is None:
            continue
        modes.append(
            PrintOption(
                _encode_ticket_option(_PAGE_OUTPUT_COLOR, option_name),
                _property_text(option, "DisplayName", capabilities_namespaces)
                or option_name[1],
                semantic_label,
            )
        )
    if not modes:
        return None

    default_mode_id = None
    if default_ticket_xml:
        try:
            default_root = ElementTree.fromstring(default_ticket_xml)
            default_namespaces = _xml_namespaces(default_ticket_xml)
            for feature in default_root.iter():
                if (
                    _local_name(feature.tag) != "Feature"
                    or _schema_name(feature.attrib.get("name", ""), default_namespaces)
                    != _PAGE_OUTPUT_COLOR
                ):
                    continue
                option = next(
                    (child for child in feature if _local_name(child.tag) == "Option"),
                    None,
                )
                if option is not None:
                    option_name = _schema_name(
                        option.attrib.get("name", ""),
                        default_namespaces,
                    )
                    if option_name is not None:
                        candidate = _encode_ticket_option(_PAGE_OUTPUT_COLOR, option_name)
                        if any(mode.id == candidate for mode in modes):
                            default_mode_id = candidate
                break
        except (ElementTree.ParseError, TypeError, ValueError):
            pass
    return ColorModeCapability(modes, default_mode_id)


def _devmode_buffer(devmode):
    import ctypes
    from ctypes import wintypes

    class PointLong(ctypes.Structure):
        _fields_ = [("x", wintypes.LONG), ("y", wintypes.LONG)]

    class PrinterMode(ctypes.Structure):
        _fields_ = [
            ("dmOrientation", ctypes.c_short),
            ("dmPaperSize", ctypes.c_short),
            ("dmPaperLength", ctypes.c_short),
            ("dmPaperWidth", ctypes.c_short),
            ("dmScale", ctypes.c_short),
            ("dmCopies", ctypes.c_short),
            ("dmDefaultSource", ctypes.c_short),
            ("dmPrintQuality", ctypes.c_short),
        ]

    class DisplayMode(ctypes.Structure):
        _fields_ = [
            ("dmPosition", PointLong),
            ("dmDisplayOrientation", wintypes.DWORD),
            ("dmDisplayFixedOutput", wintypes.DWORD),
        ]

    class ModeUnion(ctypes.Union):
        _fields_ = [
            ("printer", PrinterMode),
            ("position", PointLong),
            ("display", DisplayMode),
        ]

    class DisplayFlagsUnion(ctypes.Union):
        _fields_ = [
            ("dmDisplayFlags", wintypes.DWORD),
            ("dmNup", wintypes.DWORD),
        ]

    class DevModeW(ctypes.Structure):
        _anonymous_ = ("u", "display_flags")
        _fields_ = [
            ("dmDeviceName", wintypes.WCHAR * 32),
            ("dmSpecVersion", wintypes.WORD),
            ("dmDriverVersion", wintypes.WORD),
            ("dmSize", wintypes.WORD),
            ("dmDriverExtra", wintypes.WORD),
            ("dmFields", wintypes.DWORD),
            ("u", ModeUnion),
            ("dmColor", ctypes.c_short),
            ("dmDuplex", ctypes.c_short),
            ("dmYResolution", ctypes.c_short),
            ("dmTTOption", ctypes.c_short),
            ("dmCollate", ctypes.c_short),
            ("dmFormName", wintypes.WCHAR * 32),
            ("dmLogPixels", wintypes.WORD),
            ("dmBitsPerPel", wintypes.DWORD),
            ("dmPelsWidth", wintypes.DWORD),
            ("dmPelsHeight", wintypes.DWORD),
            ("display_flags", DisplayFlagsUnion),
            ("dmDisplayFrequency", wintypes.DWORD),
            ("dmICMMethod", wintypes.DWORD),
            ("dmICMIntent", wintypes.DWORD),
            ("dmMediaType", wintypes.DWORD),
            ("dmDitherType", wintypes.DWORD),
            ("dmReserved1", wintypes.DWORD),
            ("dmReserved2", wintypes.DWORD),
            ("dmPanningWidth", wintypes.DWORD),
            ("dmPanningHeight", wintypes.DWORD),
        ]

    mode = DevModeW()
    mode.dmDeviceName = getattr(devmode, "DeviceName", "") or ""
    mode.dmSpecVersion = getattr(devmode, "SpecVersion", 0)
    mode.dmDriverVersion = getattr(devmode, "DriverVersion", 0)
    mode.dmSize = ctypes.sizeof(DevModeW)
    mode.dmFields = getattr(devmode, "Fields", 0)
    values = {
        "dmOrientation": "Orientation",
        "dmPaperSize": "PaperSize",
        "dmPaperLength": "PaperLength",
        "dmPaperWidth": "PaperWidth",
        "dmScale": "Scale",
        "dmCopies": "Copies",
        "dmDefaultSource": "DefaultSource",
        "dmPrintQuality": "PrintQuality",
        "dmColor": "Color",
        "dmDuplex": "Duplex",
        "dmYResolution": "YResolution",
        "dmTTOption": "TTOption",
        "dmCollate": "Collate",
        "dmLogPixels": "LogPixels",
        "dmBitsPerPel": "BitsPerPel",
        "dmPelsWidth": "PelsWidth",
        "dmPelsHeight": "PelsHeight",
        "dmDisplayFlags": "DisplayFlags",
        "dmNup": "Nup",
        "dmDisplayFrequency": "DisplayFrequency",
        "dmICMMethod": "ICMMethod",
        "dmICMIntent": "ICMIntent",
        "dmMediaType": "MediaType",
        "dmDitherType": "DitherType",
        "dmReserved1": "Reserved1",
        "dmReserved2": "Reserved2",
        "dmPanningWidth": "PanningWidth",
        "dmPanningHeight": "PanningHeight",
    }
    for target, source in values.items():
        setattr(mode, target, getattr(devmode, source, 0) or 0)
    mode.dmFormName = getattr(devmode, "FormName", "") or ""
    driver_data = getattr(devmode, "DriverData", b"") or b""
    if len(driver_data) > 0xFFFF:
        raise OSError("The printer returned oversized private DEVMODE data.")
    mode.dmDriverExtra = len(driver_data)
    return ctypes.create_string_buffer(
        ctypes.string_at(ctypes.addressof(mode), ctypes.sizeof(mode)) + driver_data
    )


def _release_com_object(pointer, wintypes):
    import ctypes

    if pointer and pointer.value:
        vtable = ctypes.cast(
            pointer,
            ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
        ).contents
        release = ctypes.WINFUNCTYPE(
            wintypes.ULONG,
            ctypes.c_void_p,
        )(vtable[2])
        release(pointer)


def _new_stream(data: bytes | None, ole32, kernel32, ctypes, wintypes):
    hglobal = ctypes.c_void_p()
    if data is not None:
        kernel32.GlobalAlloc.argtypes = [wintypes.UINT, ctypes.c_size_t]
        kernel32.GlobalAlloc.restype = ctypes.c_void_p
        hglobal = kernel32.GlobalAlloc(0x0002, max(1, len(data)))
        if not hglobal:
            raise OSError("Could not allocate a PrintTicket stream.")
        kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
        kernel32.GlobalLock.restype = ctypes.c_void_p
        pointer = kernel32.GlobalLock(hglobal)
        if not pointer:
            kernel32.GlobalFree(hglobal)
            raise OSError("Could not lock a PrintTicket stream.")
        try:
            if data:
                ctypes.memmove(pointer, data, len(data))
        finally:
            kernel32.GlobalUnlock(hglobal)
    stream = ctypes.c_void_p()
    ole32.CreateStreamOnHGlobal.argtypes = [
        ctypes.c_void_p,
        wintypes.BOOL,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    ole32.CreateStreamOnHGlobal.restype = ctypes.c_long
    result = ole32.CreateStreamOnHGlobal(hglobal, True, ctypes.byref(stream))
    if result < 0:
        if hglobal:
            kernel32.GlobalFree(hglobal)
        raise OSError("Could not create a PrintTicket stream.")
    return stream


def _stream_bytes(stream, ole32, kernel32, ctypes, wintypes) -> bytes:
    get_hglobal = ole32.GetHGlobalFromStream
    get_hglobal.argtypes = [ctypes.c_void_p, ctypes.POINTER(ctypes.c_void_p)]
    get_hglobal.restype = ctypes.c_long
    hglobal = ctypes.c_void_p()
    if get_hglobal(stream, ctypes.byref(hglobal)) < 0:
        raise OSError("Could not read the PrintTicket stream.")
    vtable = ctypes.cast(
        stream,
        ctypes.POINTER(ctypes.POINTER(ctypes.c_void_p)),
    ).contents
    seek = ctypes.WINFUNCTYPE(
        ctypes.c_long,
        ctypes.c_void_p,
        ctypes.c_longlong,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_ulonglong),
    )(vtable[5])
    size = ctypes.c_ulonglong()
    if seek(stream, 0, 2, ctypes.byref(size)) < 0 or size.value == 0:
        return b""
    if seek(stream, 0, 0, None) < 0:
        raise OSError("Could not rewind the PrintTicket stream.")
    kernel32.GlobalLock.argtypes = [ctypes.c_void_p]
    kernel32.GlobalLock.restype = ctypes.c_void_p
    pointer = kernel32.GlobalLock(hglobal)
    if not pointer:
        raise OSError("Could not access the PrintTicket stream.")
    try:
        return ctypes.string_at(pointer, size.value)
    finally:
        kernel32.GlobalUnlock(hglobal)


def _with_print_ticket_provider(printer_name: str):
    import ctypes
    from ctypes import wintypes

    if os.name != "nt":
        raise OSError("Windows PrintTicket APIs are unavailable.")
    ole32 = ctypes.WinDLL("ole32", use_last_error=True)
    prntvpt = ctypes.WinDLL("prntvpt.dll", use_last_error=True)
    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    init = ole32.CoInitializeEx
    init.argtypes = [ctypes.c_void_p, wintypes.DWORD]
    init.restype = ctypes.c_long
    init_result = init(None, 0)
    changed_mode = ctypes.c_long(0x80010106).value
    if init_result < 0 and init_result != changed_mode:
        raise OSError("Could not initialize Windows PrintTicket support.")
    provider = ctypes.c_void_p()
    open_provider = prntvpt.PTOpenProvider
    open_provider.argtypes = [
        wintypes.LPCWSTR,
        wintypes.DWORD,
        ctypes.POINTER(ctypes.c_void_p),
    ]
    open_provider.restype = ctypes.c_long
    if open_provider(printer_name, 1, ctypes.byref(provider)) < 0:
        if init_result >= 0:
            ole32.CoUninitialize()
        raise OSError("The printer does not provide PrintTicket support.")
    return ctypes, wintypes, ole32, prntvpt, kernel32, init_result, provider


def _close_print_ticket_provider(state) -> None:
    ctypes, wintypes, ole32, prntvpt, _, init_result, provider = state
    if provider.value:
        close_provider = prntvpt.PTCloseProvider
        close_provider.argtypes = [ctypes.c_void_p]
        close_provider.restype = ctypes.c_long
        close_provider(provider)
    if init_result >= 0:
        ole32.CoUninitialize()


def _devmode_to_print_ticket_xml(printer_name: str, devmode) -> bytes | None:
    if devmode is None or os.name != "nt":
        return None
    streams = []
    state = None
    try:
        state = _with_print_ticket_provider(printer_name)
        ctypes, wintypes, ole32, prntvpt, kernel32, _, provider = state
        raw = _devmode_buffer(devmode)
        stream = _new_stream(None, ole32, kernel32, ctypes, wintypes)
        streams.append(stream)
        convert = prntvpt.PTConvertDevModeToPrintTicket
        convert.argtypes = [
            ctypes.c_void_p,
            wintypes.ULONG,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
        ]
        convert.restype = ctypes.c_long
        result = convert(provider, len(raw), raw, _PRINT_TICKET_SCOPE_JOB, stream)
        if result < 0:
            return None
        return _stream_bytes(stream, ole32, kernel32, ctypes, wintypes)
    except Exception:
        return None
    finally:
        if state is not None:
            for stream in streams:
                _release_com_object(stream, state[1])
            _close_print_ticket_provider(state)


def _apply_devmode_bytes(devmode, raw: bytes):
    import ctypes
    from ctypes import wintypes

    # Parse the documented DEVMODEW public fields; private bytes remain opaque.
    public_size = int.from_bytes(raw[68:70], "little")
    driver_extra = int.from_bytes(raw[70:72], "little")
    if (
        len(raw) < 220
        or public_size < 220
        or public_size + driver_extra > len(raw)
    ):
        raise OSError("The printer returned invalid DEVMODE boundaries.")
    offsets = {
        "Orientation": (76, ctypes.c_short),
        "PaperSize": (78, ctypes.c_short),
        "PaperLength": (80, ctypes.c_short),
        "PaperWidth": (82, ctypes.c_short),
        "Scale": (84, ctypes.c_short),
        "Copies": (86, ctypes.c_short),
        "DefaultSource": (88, ctypes.c_short),
        "PrintQuality": (90, ctypes.c_short),
        "Color": (92, ctypes.c_short),
        "Duplex": (94, ctypes.c_short),
        "YResolution": (96, ctypes.c_short),
        "TTOption": (98, ctypes.c_short),
        "Collate": (100, ctypes.c_short),
        "LogPixels": (166, wintypes.WORD),
        "BitsPerPel": (168, wintypes.DWORD),
        "PelsWidth": (172, wintypes.DWORD),
        "PelsHeight": (176, wintypes.DWORD),
        "DisplayFlags": (180, wintypes.DWORD),
        "DisplayFrequency": (184, wintypes.DWORD),
        "ICMMethod": (188, wintypes.DWORD),
        "ICMIntent": (192, wintypes.DWORD),
        "MediaType": (196, wintypes.DWORD),
        "DitherType": (200, wintypes.DWORD),
        "Reserved1": (204, wintypes.DWORD),
        "Reserved2": (208, wintypes.DWORD),
        "PanningWidth": (212, wintypes.DWORD),
        "PanningHeight": (216, wintypes.DWORD),
    }
    for name, (offset, value_type) in offsets.items():
        setattr(devmode, name, value_type.from_buffer_copy(raw, offset).value)
    buffer = ctypes.create_string_buffer(raw)
    device_name = ctypes.wstring_at(ctypes.addressof(buffer), 32)
    if device_name:
        try:
            devmode.DeviceName = device_name[:31]
        except AttributeError:
            pass
    form_name = ctypes.wstring_at(ctypes.addressof(buffer) + 102, 32)
    if form_name:
        try:
            devmode.FormName = form_name[:31]
        except AttributeError:
            pass
    devmode.DriverData = raw[public_size:public_size + driver_extra]
    fields = int.from_bytes(raw[72:76], "little")
    try:
        devmode.Fields = fields
    except AttributeError:
        pass
    return devmode


def _delta_ticket(option_id: str, *, include_borderless: bool = False) -> bytes:
    selected = _decode_ticket_option(option_id)
    if selected is None:
        raise OSError("The requested borderless expansion value is invalid.")
    feature_name, option_name = selected
    namespaces = {
        "psf": _PRINT_SCHEMA_FRAMEWORK,
        "psk": _PRINT_SCHEMA_KEYWORDS,
        "pm0": feature_name[0],
        "pm1": option_name[0],
    }
    for prefix, uri in namespaces.items():
        ElementTree.register_namespace(prefix, uri)

    def qname(uri: str, local: str) -> str:
        prefix = next((key for key, value in namespaces.items() if value == uri), None)
        if prefix is None:
            prefix = f"pm{len(namespaces)}"
            namespaces[prefix] = uri
            ElementTree.register_namespace(prefix, uri)
        return f"{prefix}:{local}"

    ticket = ElementTree.Element(f"{{{_PRINT_SCHEMA_FRAMEWORK}}}PrintTicket", {"version": "1"})
    if include_borderless:
        borderless = ElementTree.SubElement(
            ticket,
            f"{{{_PRINT_SCHEMA_FRAMEWORK}}}Feature",
            {"name": "psk:PageBorderless"},
        )
        ElementTree.SubElement(
            borderless,
            f"{{{_PRINT_SCHEMA_FRAMEWORK}}}Option",
            {"name": "psk:Borderless"},
        )
    expansion = ElementTree.SubElement(
        ticket,
        f"{{{_PRINT_SCHEMA_FRAMEWORK}}}Feature",
        {"name": qname(*feature_name)},
    )
    ElementTree.SubElement(
        expansion,
        f"{{{_PRINT_SCHEMA_FRAMEWORK}}}Option",
        {"name": qname(*option_name)},
    )
    return ElementTree.tostring(ticket, encoding="utf-8", xml_declaration=True)


def _apply_print_ticket_expansion(printer_name: str, devmode, option_id: str):
    if os.name != "nt":
        raise OSError("Windows PrintTicket APIs are unavailable.")
    option_info = _decode_ticket_option(option_id)
    if option_info is None:
        raise OSError("The requested borderless expansion value is invalid.")
    base_ticket = _devmode_to_print_ticket_xml(printer_name, devmode)
    capabilities = _query_print_capabilities_xml(printer_name, devmode)
    support, expansions, _, _ = _borderless_capability_data(capabilities, base_ticket)
    selected = next(
        (option for option in expansions if option.id == option_id and option.amount_mm is not None),
        None,
    )
    if not support or selected is None:
        raise OSError("The selected borderless expansion is not supported for this paper and media.")
    return _apply_print_ticket_option(
        printer_name,
        devmode,
        option_id,
        require_borderless=True,
    )


def _apply_print_ticket_high_speed(printer_name: str, devmode, enabled: bool):
    if os.name != "nt":
        raise OSError("Windows PrintTicket APIs are unavailable.")
    base_ticket = _devmode_to_print_ticket_xml(printer_name, devmode)
    capabilities = _query_print_capabilities_xml(printer_name, devmode)
    setting = _high_speed_capability_data(capabilities, base_ticket)
    option_id = None
    if setting is not None:
        option_id = (
            setting.enabled_option_id if enabled else setting.disabled_option_id
        )
    if option_id is None:
        raise OSError("The selected high-speed setting is not supported for this paper and media.")
    return _apply_print_ticket_option(printer_name, devmode, option_id)


def _apply_print_ticket_color_mode(printer_name: str, devmode, option_id: str):
    if not os.name == "nt":
        raise OSError("Windows PrintTicket APIs are unavailable.")
    base_ticket = _devmode_to_print_ticket_xml(printer_name, devmode)
    capabilities = _query_print_capabilities_xml(printer_name, devmode)
    color_mode = _color_mode_capability_data(capabilities, base_ticket)
    if (
        color_mode is None
        or not any(mode.id == option_id for mode in color_mode.modes)
        or not any(mode.semantic_label == "Color" for mode in color_mode.modes)
        or not any(mode.semantic_label == "Black and white" for mode in color_mode.modes)
    ):
        raise OSError("The selected color mode is not supported for this paper and media.")
    return _apply_print_ticket_option(printer_name, devmode, option_id)


def _apply_print_ticket_option(
    printer_name: str,
    devmode,
    option_id: str,
    *,
    require_borderless: bool = False,
):
    option_info = _decode_ticket_option(option_id)
    if option_info is None:
        raise OSError("The requested PrintTicket option is invalid.")
    base_ticket = _devmode_to_print_ticket_xml(printer_name, devmode)
    if base_ticket is None:
        raise OSError("The printer did not provide job settings for this PrintTicket option.")

    state = None
    streams = []
    try:
        state = _with_print_ticket_provider(printer_name)
        ctypes, wintypes, ole32, prntvpt, kernel32, _, provider = state
        base_stream = _new_stream(base_ticket, ole32, kernel32, ctypes, wintypes)
        delta_stream = _new_stream(
            _delta_ticket(option_id, include_borderless=require_borderless),
            ole32,
            kernel32,
            ctypes,
            wintypes,
        )
        result_stream = _new_stream(None, ole32, kernel32, ctypes, wintypes)
        streams.extend((base_stream, delta_stream, result_stream))

        merge = prntvpt.PTMergeAndValidatePrintTicket
        merge.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_void_p,
            ctypes.POINTER(ctypes.c_void_p),
        ]
        merge.restype = ctypes.c_long
        error_message = ctypes.c_void_p()
        result = merge(
            provider,
            base_stream,
            delta_stream,
            _PRINT_TICKET_SCOPE_JOB,
            result_stream,
            ctypes.byref(error_message),
        )
        if error_message.value:
            ole32.SysFreeString(error_message)
        if result != 0x00040001:
            raise OSError("The printer rejected the requested PrintTicket setting.")
        merged_ticket = _stream_bytes(result_stream, ole32, kernel32, ctypes, wintypes)
        merged_root = ElementTree.fromstring(merged_ticket)
        merged_namespaces = _xml_namespaces(merged_ticket)
        if require_borderless and not _feature_option(
            merged_root,
            (_PRINT_SCHEMA_KEYWORDS, "PageBorderless"),
            (_PRINT_SCHEMA_KEYWORDS, "Borderless"),
            merged_namespaces,
        ):
            raise OSError("The printer did not retain the requested borderless setting.")
        if not any(
            _local_name(feature.tag) == "Feature"
            and _schema_name(feature.attrib.get("name", ""), merged_namespaces) == option_info[0]
            and any(
                _local_name(option.tag) == "Option"
                and _schema_name(option.attrib.get("name", ""), merged_namespaces) == option_info[1]
                for option in feature
            )
            for feature in merged_root.iter()
        ):
            raise OSError("The printer did not retain the requested PrintTicket option.")
        convert = prntvpt.PTConvertPrintTicketToDevMode
        convert.argtypes = [
            ctypes.c_void_p,
            ctypes.c_void_p,
            ctypes.c_int,
            ctypes.c_int,
            ctypes.POINTER(wintypes.ULONG),
            ctypes.POINTER(ctypes.c_void_p),
            ctypes.POINTER(ctypes.c_void_p),
        ]
        convert.restype = ctypes.c_long
        output_size = wintypes.ULONG()
        output_pointer = ctypes.c_void_p()
        error_message = ctypes.c_void_p()
        result = convert(
            provider,
            result_stream,
            1,
            _PRINT_TICKET_SCOPE_JOB,
            ctypes.byref(output_size),
            ctypes.byref(output_pointer),
            ctypes.byref(error_message),
        )
        if error_message.value:
            ole32.SysFreeString(error_message)
        if result < 0 or not output_pointer.value or not output_size.value:
            raise OSError("The printer could not apply the requested PrintTicket setting.")
        try:
            raw = ctypes.string_at(output_pointer, output_size.value)
            return _apply_devmode_bytes(devmode, raw)
        finally:
            release_memory = prntvpt.PTReleaseMemory
            release_memory.argtypes = [ctypes.c_void_p]
            release_memory.restype = None
            release_memory(output_pointer)
    finally:
        if state is not None:
            for stream in streams:
                _release_com_object(stream, state[1])
            _close_print_ticket_provider(state)


class WindowsPrinterAdapter(PrinterAdapter):
    def __init__(
        self,
        win32print_module=None,
        win32con_module=None,
        print_ticket_query: Callable[[str, object], bytes | str | None] | None = None,
        print_ticket_apply: Callable[[str, object, str], object] | None = None,
        high_speed_ticket_apply: Callable[[str, object, bool], object] | None = None,
        color_mode_ticket_apply: Callable[[str, object, str], object] | None = None,
    ) -> None:
        try:
            if win32print_module is None:
                import win32print as win32print_module
            if win32con_module is None:
                import win32con as win32con_module
        except ImportError as error:
            raise AgentError(
                "PRINTER_SUPPORT_UNAVAILABLE",
                "Windows printer support requires pywin32.",
                503,
            ) from error
        self._win32print = win32print_module
        self._win32con = win32con_module
        self._print_ticket_query = (
            print_ticket_query
            if print_ticket_query is not None
            else None
        )
        self._print_ticket_apply = (
            print_ticket_apply
            if print_ticket_apply is not None
            else _apply_print_ticket_expansion
        )
        self._high_speed_ticket_apply = (
            high_speed_ticket_apply
            if high_speed_ticket_apply is not None
            else _apply_print_ticket_high_speed
        )
        self._color_mode_ticket_apply = (
            color_mode_ticket_apply
            if color_mode_ticket_apply is not None
            else _apply_print_ticket_color_mode
        )
        self._settings: dict[str, PrintSettings] = {}

    def list_printers(self) -> list[PrinterSummary]:
        api = self._win32print
        try:
            default_name = api.GetDefaultPrinter()
        except Exception:
            default_name = None
        records = api.EnumPrinters(
            api.PRINTER_ENUM_LOCAL | api.PRINTER_ENUM_CONNECTIONS,
            None,
            2,
        )
        return [
            PrinterSummary(record["pPrinterName"], record["pPrinterName"] == default_name)
            for record in records
            if record.get("pPrinterName")
        ]

    def get_capabilities(
        self,
        printer_name: str,
        paper_size_id: str | None = None,
        media_type_id: str | None = None,
    ) -> PrinterCapabilities:
        record = self._printer_record(printer_name)
        api = self._win32print
        constants = self._win32con
        port_name = record.get("pPortName")

        def capability(constant_name: str):
            constant = getattr(constants, constant_name, None)
            if constant is None:
                return []
            try:
                value = api.DeviceCapabilities(printer_name, port_name, constant)
            except Exception:
                return []
            return list(value) if value is not None else []

        paper_ids = capability("DC_PAPERS")
        paper_names = capability("DC_PAPERNAMES")
        paper_sizes = capability("DC_PAPERSIZE")
        papers = []
        for index in range(max(len(paper_ids), len(paper_names))):
            paper_id = paper_ids[index] if index < len(paper_ids) else None
            paper_name = paper_names[index] if index < len(paper_names) else None
            size = paper_sizes[index] if index < len(paper_sizes) else None
            width_mm = height_mm = None
            if isinstance(size, dict):
                width, height = size.get("x"), size.get("y")
            elif size and len(size) >= 2:
                width, height = size[0], size[1]
            else:
                width = height = None
            if (
                isinstance(width, (int, float))
                and not isinstance(width, bool)
                and isinstance(height, (int, float))
                and not isinstance(height, bool)
                and width > 0
                and height > 0
            ):
                width_mm, height_mm = width / 10, height / 10
            option_id = str(paper_id) if paper_id is not None else str(paper_name)
            papers.append(
                PaperSizeOption(
                    option_id,
                    str(paper_name) if paper_name is not None else option_id,
                    width_mm,
                    height_mm,
                )
            )

        media_types = self._options(
            capability("DC_MEDIATYPES"),
            capability("DC_MEDIATYPENAMES"),
        )
        has_context = paper_size_id is not None or media_type_id is not None
        context_devmode = record.get("pDevMode")
        context_is_valid = not has_context
        if (
            has_context
            and paper_size_id is not None
            and media_type_id is not None
            and self._match_option(papers, paper_size_id) is not None
            and self._match_option(media_types, media_type_id) is not None
        ):
            context_devmode = self._context_devmode(
                context_devmode,
                paper_size_id,
                media_type_id,
            )
            context_is_valid = context_devmode is not None
        elif has_context:
            context_devmode = None
        quality_levels = self._options(capability("DC_QUALITY"), [])
        for option in quality_levels:
            semantic_label = {
                "-3": "Standard",
                "-4": "High Quality",
            }.get(option.id)
            if semantic_label is not None:
                option.semantic_label = semantic_label
        for resolution in capability("DC_ENUMRESOLUTIONS"):
            if isinstance(resolution, dict):
                x_dpi = resolution.get("xdpi")
                y_dpi = resolution.get("ydpi")
            elif isinstance(resolution, (list, tuple)) and len(resolution) >= 2:
                x_dpi, y_dpi = resolution[:2]
            else:
                continue
            if (
                isinstance(x_dpi, (int, float))
                and not isinstance(x_dpi, bool)
                and isinstance(y_dpi, (int, float))
                and not isinstance(y_dpi, bool)
                and x_dpi > 0
                and y_dpi > 0
            ):
                quality_levels.append(
                    PrintOption(
                        f"resolution:{x_dpi}x{y_dpi}",
                        f"{x_dpi} × {y_dpi} dpi",
                    )
                )
        if not quality_levels:
            devmode = record.get("pDevMode")
            print_quality = self._devmode_value(devmode, "PrintQuality")
            if isinstance(print_quality, int) and not isinstance(print_quality, bool):
                if print_quality < 0:
                    quality_levels.append(PrintOption(str(print_quality), "Driver default"))
                elif print_quality > 0:
                    y_resolution = self._devmode_value(devmode, "YResolution")
                    y_dpi = (
                        y_resolution
                        if isinstance(y_resolution, int)
                        and not isinstance(y_resolution, bool)
                        and y_resolution > 0
                        else print_quality
                    )
                    quality_levels.append(
                        PrintOption(
                            f"resolution:{print_quality}x{y_dpi}",
                            f"{print_quality} × {y_dpi} dpi",
                        )
                    )
        default_ticket_xml = None
        if context_is_valid:
            try:
                default_ticket_xml = _devmode_to_print_ticket_xml(
                    printer_name,
                    context_devmode,
                )
                if self._print_ticket_query is not None:
                    borderless_xml = self._print_ticket_query(
                        printer_name,
                        context_devmode,
                    )
                else:
                    borderless_xml = _query_print_capabilities_xml(
                        printer_name,
                        context_devmode,
                    )
            except Exception:
                borderless_xml = None
        else:
            borderless_xml = None
        (
            ticket_supports_borderless,
            reported_expansions,
            default_expansion_id,
            borderless_default,
        ) = _borderless_capability_data(borderless_xml, default_ticket_xml)
        high_speed = _high_speed_capability_data(borderless_xml, default_ticket_xml)
        if high_speed is not None:
            for enabled in (True, False):
                try:
                    if has_context:
                        candidate_record = self._printer_record(printer_name)
                        candidate_devmode = self._context_devmode(
                            candidate_record.get("pDevMode"),
                            paper_size_id,
                            media_type_id,
                        )
                    else:
                        candidate_devmode = self._printer_record(printer_name).get("pDevMode")
                    if candidate_devmode is None:
                        raise OSError("The selected paper and media cannot be applied.")
                    self._high_speed_ticket_apply(
                        printer_name,
                        candidate_devmode,
                        enabled,
                    )
                except Exception:
                    high_speed = None
                    break
        color_mode = _color_mode_capability_data(borderless_xml, default_ticket_xml)
        if color_mode is not None:
            applied_modes = []
            for mode in color_mode.modes:
                try:
                    candidate_record = self._printer_record(printer_name)
                    source_devmode = candidate_record.get("pDevMode")
                    if has_context:
                        candidate_devmode = self._context_devmode(
                            source_devmode,
                            paper_size_id,
                            media_type_id,
                        )
                    else:
                        try:
                            candidate_devmode = copy.copy(source_devmode)
                        except TypeError:
                            candidate_devmode = source_devmode
                    if candidate_devmode is None:
                        raise OSError("The selected paper and media cannot be applied.")
                    applied = self._color_mode_ticket_apply(
                        printer_name,
                        candidate_devmode,
                        mode.id,
                    )
                    if applied is not None:
                        applied_modes.append(mode)
                except Exception:
                    continue
            color_mode = ColorModeCapability(
                applied_modes,
                color_mode.default_mode_id
                if any(mode.id == color_mode.default_mode_id for mode in applied_modes)
                else None,
            ) if applied_modes else None
        paper_id = self._devmode_value(context_devmode, "PaperSize")
        media_id = self._devmode_value(context_devmode, "MediaType")
        applied_expansions = []
        if (
            ticket_supports_borderless
            and paper_id is not None
            and media_id is not None
        ):
            for option in reported_expansions:
                try:
                    if has_context:
                        candidate_record = self._printer_record(printer_name)
                        candidate_devmode = self._context_devmode(
                            candidate_record.get("pDevMode"),
                            paper_size_id,
                            media_type_id,
                        )
                    else:
                        candidate_devmode = self._printer_record(printer_name).get("pDevMode")
                    if candidate_devmode is None:
                        continue
                    self._print_ticket_apply(
                        printer_name,
                        candidate_devmode,
                        option.id,
                    )
                except Exception:
                    continue
                applied_expansions.append(option)
        supports_borderless = ticket_supports_borderless and any(
            option.amount_mm is not None for option in applied_expansions
        )
        if not supports_borderless:
            default_expansion_id = None
            borderless_default = False
        elif default_expansion_id not in {option.id for option in applied_expansions}:
            default_expansion_id = None

        return PrinterCapabilities(
            paper_sizes=papers,
            media_types=media_types,
            quality_levels=quality_levels,
            supports_borderless=supports_borderless,
            color_owners=[ColorOwner.DRIVER],
            borderless_paper_size_id=str(paper_id) if supports_borderless else None,
            borderless_media_type_id=str(media_id) if supports_borderless else None,
            borderless_expansions=applied_expansions,
            default_borderless_expansion_id=default_expansion_id,
            borderless_default=borderless_default,
            high_speed=high_speed,
            color_mode=color_mode,
        )

    def _context_devmode(
        self,
        devmode,
        paper_size_id: str,
        media_type_id: str,
    ):
        if devmode is None:
            return None
        try:
            paper_size = int(paper_size_id)
            media_type = int(media_type_id)
            paper_flag = self._win32con.DM_PAPERSIZE
            media_flag = self._win32con.DM_MEDIATYPE
            try:
                selected = copy.copy(devmode)
            except TypeError:
                # EnumPrinters returns a local DEVMODE snapshot; no system default is written.
                selected = devmode
            selected.PaperSize = paper_size
            selected.MediaType = media_type
            selected.Fields = (
                self._devmode_value(selected, "Fields") or 0
            ) | paper_flag | media_flag
            return selected
        except (AttributeError, TypeError, ValueError, OverflowError):
            return None

    def get_settings(self, printer_name: str) -> PrintSettings:
        if printer_name in self._settings:
            return self._settings[printer_name]

        record = self._printer_record(printer_name)
        devmode = record.get("pDevMode")
        capabilities = self.get_capabilities(printer_name)
        paper_id = self._devmode_value(devmode, "PaperSize")
        media_id = self._devmode_value(devmode, "MediaType")
        quality_id = self._devmode_value(devmode, "PrintQuality")
        y_resolution = self._devmode_value(devmode, "YResolution")
        paper = self._match_option(capabilities.paper_sizes, paper_id)
        media = self._match_option(capabilities.media_types, media_id)
        quality = self._match_option(capabilities.quality_levels, quality_id)
        if quality is None and isinstance(quality_id, int) and quality_id > 0:
            y_dpi = y_resolution if isinstance(y_resolution, int) and y_resolution > 0 else quality_id
            quality = self._match_option(
                capabilities.quality_levels,
                f"resolution:{quality_id}x{y_dpi}",
            )
        if (
            paper is None
            or paper.width_mm is None
            or paper.height_mm is None
            or media is None
            or quality is None
        ):
            raise AgentError(
                "PRINTER_SETTINGS_UNAVAILABLE",
                "The printer driver did not report complete default settings.",
                503,
            )

        return PrintSettings(
            printer_name=printer_name,
            paper_size_id=paper.id,
            width_mm=paper.width_mm,
            height_mm=paper.height_mm,
            fit_mode=FitMode.FIT,
            media_type_id=media.id,
            quality_id=quality.id,
            borderless=(
                capabilities.supports_borderless
                and capabilities.borderless_default
                and capabilities.default_borderless_expansion_id is not None
            ),
            profile_id=None,
            rendering_intent=RenderingIntent.PERCEPTUAL,
            color_owner=ColorOwner.DRIVER,
            borderless_expansion_id=(
                capabilities.default_borderless_expansion_id
                if capabilities.supports_borderless and capabilities.borderless_default
                else None
            ),
            borderless_expansion_mm=next(
                (
                    option.amount_mm
                    for option in capabilities.borderless_expansions
                    if option.id == capabilities.default_borderless_expansion_id
                ),
                None,
            ),
        )

    def apply_settings(self, printer_name: str, settings: PrintSettings) -> None:
        self._printer_record(printer_name)
        if settings.printer_name != printer_name:
            raise AgentError(
                "PRINTER_SETTINGS_MISMATCH",
                "Settings must match the selected printer.",
                400,
            )
        # Keep app settings local; changing global Windows printer defaults affects other apps.
        self._settings[printer_name] = settings

    def _printer_record(self, printer_name: str) -> dict:
        records = self._win32print.EnumPrinters(
            self._win32print.PRINTER_ENUM_LOCAL
            | self._win32print.PRINTER_ENUM_CONNECTIONS,
            None,
            2,
        )
        for record in records:
            if record.get("pPrinterName") == printer_name:
                return record
        raise AgentError("PRINTER_NOT_FOUND", "Printer was not found.", 404)

    @staticmethod
    def _options(ids, names) -> list[PrintOption]:
        return [
            PrintOption(
                str(ids[index]) if index < len(ids) else str(names[index]),
                str(names[index]) if index < len(names) else str(ids[index]),
            )
            for index in range(max(len(ids), len(names)))
        ]

    @staticmethod
    def _devmode_value(devmode, name: str):
        if devmode is None:
            return None
        value = getattr(devmode, name, None)
        return value if value is not None else getattr(devmode, "dm" + name, None)

    @staticmethod
    def _match_option(options, value):
        if value is None:
            return None
        return next((option for option in options if option.id == str(value)), None)
