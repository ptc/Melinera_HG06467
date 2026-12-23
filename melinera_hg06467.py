"""Polished ZHA quirk for Lidl/Melinera HG06467.

Device:
    manufacturer: _TZE200_s8gkrkxk
    model:        TS0601

Target:
    Home Assistant 2026.8.x
    zha 2.1.x
    zha-quirks 2.2.x

Implemented:
- XY color control -> Tuya DP2/DP5
- color temperature -> Tuya DP2/DP4
- incoming DP3 brightness -> ZHA LevelControl state
- incoming DP4 color temperature -> ZHA Color state
- incoming DP5 HSB -> ZHA XY + brightness state
- DP6 effects as a separate ZHA select entity

Known device protocol:
    DP2 = mode: 0 white, 1 color, 2 effect
    DP3 = brightness: 0..1000
    DP4 = color temperature: 0..1000
    DP5 = ASCII hex string HHHHSSSSBBBB
    DP6 = ASCII string: EE SS [RRGGBB ...]
          EE = effect code 00..0f
          SS = decimal speed 00..64
"""

from __future__ import annotations

import colorsys
import enum
from typing import Any, Final

import zigpy.types as t
from zigpy.zcl import foundation
from zigpy.zcl.clusters.general import LevelControl
from zigpy.zcl.clusters.lighting import Color

from zhaquirks.builder import EntityType
from zhaquirks.clusters import CustomCluster
from zhaquirks.tuya.builder import TuyaQuirkBuilder
from zhaquirks.tuya.mcu import DPToAttributeMapping, TuyaMCUCluster


COLOR_TEMP_MIN = 250
COLOR_TEMP_MAX = 454


class SilvercrestMode(enum.IntEnum):
    WHITE = 0
    COLOR = 1
    EFFECT = 2


class SilvercrestEffect(t.enum8):
    Steady = 0x00
    Snow = 0x01
    Rainbow = 0x02
    Snake = 0x03
    Twinkle = 0x04
    Firework = 0x05
    Horizontal_flag = 0x06
    Waves = 0x07
    Updown = 0x08
    Vintage = 0x09
    Fading = 0x0A
    Collide = 0x0B
    Strobe = 0x0C
    Sparkles = 0x0D
    Carnaval = 0x0E
    Glow = 0x0F


class SilvercrestColorPalette(t.enum8):
    Default = 0x00
    White_red = 0x01
    Red_green = 0x02
    White_blue = 0x03
    Warm_gold = 0x04
    Red_gold = 0x05
    Christmas = 0x06


_EFFECT_COLOR_COUNTS: dict[int, int] = {
    SilvercrestEffect.Steady: 1,
    SilvercrestEffect.Snow: 1,
    SilvercrestEffect.Rainbow: 0,
    SilvercrestEffect.Snake: 6,
    SilvercrestEffect.Twinkle: 2,
    SilvercrestEffect.Firework: 2,
    SilvercrestEffect.Horizontal_flag: 3,
    SilvercrestEffect.Waves: 3,
    SilvercrestEffect.Updown: 2,
    SilvercrestEffect.Vintage: 1,
    SilvercrestEffect.Fading: 1,
    SilvercrestEffect.Collide: 1,
    SilvercrestEffect.Strobe: 5,
    SilvercrestEffect.Sparkles: 3,
    SilvercrestEffect.Carnaval: 6,
    SilvercrestEffect.Glow: 6,
}

_PALETTE_COLORS: dict[int, list[str]] = {
    SilvercrestColorPalette.White_red: ["ffffff", "ff0000"],
    SilvercrestColorPalette.Red_green: ["ff0000", "00ff00"],
    SilvercrestColorPalette.White_blue: ["ffffff", "0000ff"],
    SilvercrestColorPalette.Warm_gold: ["ffaa44", "ff6600"],
    SilvercrestColorPalette.Red_gold: ["ff0000", "ffaa00"],
    SilvercrestColorPalette.Christmas: ["ff0000", "00ff00", "ffffff"],
}


def clamp(v: float, lo: float, hi: float) -> float:
    return max(lo, min(hi, v))


def hsb_string_to_parts(value: Any) -> tuple[int, int, int]:
    """Decode the HG06467 12-char HHHHSSSSBBBB string."""
    s = str(value)
    if len(s) < 12:
        return (0, 0, 1000)

    try:
        h = int(s[0:4], 16)
        sat = int(s[4:8], 16)
        bri = int(s[8:12], 16)
    except ValueError:
        return (0, 0, 1000)

    return (
        int(clamp(h, 0, 359)),
        int(clamp(sat, 0, 1000)),
        int(clamp(bri, 0, 1000)),
    )


def hs_to_xy_raw(hue_deg: int, sat_1000: int) -> tuple[int, int]:
    """Convert device HSV chromaticity to Zigbee CIE xy."""
    h = (hue_deg % 360) / 360.0
    s = clamp(sat_1000 / 1000.0, 0.0, 1.0)

    # V does not affect xy chromaticity; use 1.0.
    r, g, b = colorsys.hsv_to_rgb(h, s, 1.0)

    # sRGB -> linear RGB
    def inv_gamma(v: float) -> float:
        return v / 12.92 if v <= 0.04045 else ((v + 0.055) / 1.055) ** 2.4

    r, g, b = inv_gamma(r), inv_gamma(g), inv_gamma(b)

    # linear sRGB -> XYZ (D65)
    X = 0.4124 * r + 0.3576 * g + 0.1805 * b
    Y = 0.2126 * r + 0.7152 * g + 0.0722 * b
    Z = 0.0193 * r + 0.1192 * g + 0.9505 * b

    total = X + Y + Z
    if total <= 1e-12:
        return (0, 0)

    x = clamp(X / total, 0.0, 1.0)
    y = clamp(Y / total, 0.0, 1.0)
    return (round(x * 65535), round(y * 65535))


def dp5_to_x(value: Any) -> int:
    h, s, _ = hsb_string_to_parts(value)
    return hs_to_xy_raw(h, s)[0]


def dp5_to_y(value: Any) -> int:
    h, s, _ = hsb_string_to_parts(value)
    return hs_to_xy_raw(h, s)[1]


def dp5_to_level(value: Any) -> int:
    _, _, b = hsb_string_to_parts(value)
    return round(clamp(b, 0, 1000) * 254 / 1000)


def dp3_to_level(value: Any) -> int:
    return round(clamp(int(value), 0, 1000) * 254 / 1000)


def dp4_to_mired(value: Any) -> int:
    """Device 0=warmest, 1000=coolest; ZHA uses mireds."""
    v = clamp(int(value), 0, 1000)
    return round(COLOR_TEMP_MAX - (v / 1000) * (COLOR_TEMP_MAX - COLOR_TEMP_MIN))


def mired_to_dp4(value: int) -> int:
    v = clamp(int(value), COLOR_TEMP_MIN, COLOR_TEMP_MAX)
    return round((COLOR_TEMP_MAX - v) * 1000 / (COLOR_TEMP_MAX - COLOR_TEMP_MIN))


_CURRENT_PALETTE: SilvercrestColorPalette = SilvercrestColorPalette.Default


def dp6_to_effect(value: Any) -> SilvercrestEffect:
    s = str(value).strip().lower()
    try:
        return SilvercrestEffect(int(s[0:2], 16))
    except (ValueError, IndexError):
        return SilvercrestEffect.Steady


def build_dp6(effect: int, palette: int = SilvercrestColorPalette.Default) -> str:
    """Build DP6 ASCII string with 50% speed and optional palette colors."""
    color_count = _EFFECT_COLOR_COUNTS.get(effect, 0)
    palette_colors = _PALETTE_COLORS.get(palette)
    if not palette_colors or color_count == 0:
        return f"{effect:02x}32"
    colors = [palette_colors[i % len(palette_colors)] for i in range(color_count)]
    return f"{effect:02x}32{''.join(colors)}"


def effect_to_dp6(value: Any) -> str:
    """Write effect with a neutral 50% speed and the active color palette."""
    return build_dp6(int(value), _CURRENT_PALETTE)


class SilvercrestColorCluster(CustomCluster, Color):
    """Color cluster translating ZCL XY/CCT commands to Tuya datapoints."""

    class AttributeDefs(Color.AttributeDefs):
        string_color_palette: Final = foundation.ZCLAttributeDef(
            id=0xEF10,
            type=SilvercrestColorPalette,
            access="rw",
            is_manufacturer_specific=True,
        )

    _CONSTANT_ATTRIBUTES = {
        Color.AttributeDefs.color_capabilities.id: (
            Color.ColorCapabilities.XY_attributes
            | Color.ColorCapabilities.Color_temperature
        ),
        Color.AttributeDefs.color_mode.id: Color.ColorMode.X_and_Y,
        Color.AttributeDefs.current_x.id: 0,
        Color.AttributeDefs.current_y.id: 0,
        Color.AttributeDefs.color_temp_physical_min.id: COLOR_TEMP_MIN,
        Color.AttributeDefs.color_temp_physical_max.id: COLOR_TEMP_MAX,
    }

    async def write_attributes(
        self,
        attributes: dict[str | int, Any],
        manufacturer: int | None = None,
    ) -> list[list[foundation.WriteAttributesStatusRecord]]:
        global _CURRENT_PALETTE

        remaining = dict(attributes)
        palette_attr_id = self.AttributeDefs.string_color_palette.id

        if "string_color_palette" in remaining or palette_attr_id in remaining:
            raw_palette = remaining.pop(
                "string_color_palette", remaining.pop(palette_attr_id, None)
            )
            palette = SilvercrestColorPalette(int(raw_palette))
            _CURRENT_PALETTE = palette
            self.update_attribute(palette_attr_id, palette)

            effect = self.endpoint.tuya_manufacturer.get("string_effect")
            effect_id = int(effect) if effect is not None else int(SilvercrestEffect.Steady)
            await self._send_tuya_dp(2, SilvercrestMode.EFFECT)
            await self._send_tuya_dp(6, build_dp6(effect_id, palette))

        if remaining:
            return await super().write_attributes(remaining, manufacturer=manufacturer)

        return [[foundation.WriteAttributesStatusRecord(foundation.Status.SUCCESS)]]

    async def _send_tuya_dp(self, dp: int, value: object) -> None:
        # Use the Tuya MCU cluster's normal conversion/write path.
        manuf: TuyaMCUCluster = self.endpoint.tuya_manufacturer

        from zhaquirks.tuya import TuyaCommand, TuyaDatapointData

        cmd = TuyaCommand(
            status=0,
            tsn=self.endpoint.device.application.get_sequence(),
            datapoints=[TuyaDatapointData(dp, value)],
        )
        await manuf.command(
            manuf.mcu_write_command,
            cmd,
            expect_reply=False,
            manufacturer=None,
        )

    def _brightness_1000(self) -> int:
        level = self.endpoint.level.get(LevelControl.AttributeDefs.current_level.name)
        if level is None:
            level = 254
        return round(clamp(int(level), 0, 254) * 1000 / 254)

    @staticmethod
    def _xy_to_hs(x_raw: int, y_raw: int) -> tuple[int, int]:
        """Convert Zigbee CIE xy to device hue 0..359 and saturation 0..1000."""
        x = clamp(int(x_raw) / 65535.0, 0.0, 1.0)
        y = clamp(int(y_raw) / 65535.0, 0.0, 1.0)

        if y <= 1e-9:
            return (0, 0)

        Y = 1.0
        X = (Y / y) * x
        Z = (Y / y) * (1.0 - x - y)

        r = 3.2406 * X - 1.5372 * Y - 0.4986 * Z
        g = -0.9689 * X + 1.8758 * Y + 0.0415 * Z
        b = 0.0557 * X - 0.2040 * Y + 1.0570 * Z

        m = max(r, g, b)
        if m > 1.0:
            r /= m
            g /= m
            b /= m

        r, g, b = max(0.0, r), max(0.0, g), max(0.0, b)

        def gamma(v: float) -> float:
            return 12.92 * v if v <= 0.0031308 else 1.055 * (v ** (1 / 2.4)) - 0.055

        r, g, b = gamma(r), gamma(g), gamma(b)
        h, s, _ = colorsys.rgb_to_hsv(r, g, b)

        return (
            int(clamp(round(h * 360), 0, 359)),
            int(clamp(round(s * 1000), 0, 1000)),
        )

    @staticmethod
    def _encode_hsb(hue_deg: int, sat_1000: int, brightness_1000: int) -> str:
        return f"{hue_deg:04x}{sat_1000:04x}{brightness_1000:04x}"

    async def command(
        self,
        command_id: foundation.GeneralCommand | int | t.uint8_t,
        *args: Any,
        manufacturer: int | t.uint16_t | None = None,
        expect_reply: bool = True,
        tsn: int | t.uint8_t | None = None,
        **kwargs: Any,
    ):
        if command_id == Color.ServerCommandDefs.move_to_color.id:
            x = kwargs.get("color_x", args[0] if len(args) > 0 else 0)
            y = kwargs.get("color_y", args[1] if len(args) > 1 else 0)

            hue_deg, sat_1000 = self._xy_to_hs(x, y)
            bri_1000 = self._brightness_1000()

            await self._send_tuya_dp(2, SilvercrestMode.COLOR)
            await self._send_tuya_dp(
                5, self._encode_hsb(hue_deg, sat_1000, bri_1000)
            )

            self.update_attribute(Color.AttributeDefs.current_x.id, int(x))
            self.update_attribute(Color.AttributeDefs.current_y.id, int(y))
            self.update_attribute(
                Color.AttributeDefs.color_mode.id,
                Color.ColorMode.X_and_Y,
            )

            return foundation.GENERAL_COMMANDS[
                foundation.GeneralCommand.Default_Response
            ].schema(command_id=command_id, status=foundation.Status.SUCCESS)

        if command_id == Color.ServerCommandDefs.move_to_color_temp.id:
            mired = kwargs.get(
                "color_temp_mireds",
                args[0] if len(args) > 0 else COLOR_TEMP_MAX,
            )

            await self._send_tuya_dp(2, SilvercrestMode.WHITE)
            await self._send_tuya_dp(4, mired_to_dp4(int(mired)))

            self.update_attribute(
                Color.AttributeDefs.color_temperature.id,
                int(clamp(int(mired), COLOR_TEMP_MIN, COLOR_TEMP_MAX)),
            )
            self.update_attribute(
                Color.AttributeDefs.color_mode.id,
                Color.ColorMode.Color_temperature,
            )

            return foundation.GENERAL_COMMANDS[
                foundation.GeneralCommand.Default_Response
            ].schema(command_id=command_id, status=foundation.Status.SUCCESS)

        return await super().command(
            command_id,
            *args,
            manufacturer=manufacturer,
            expect_reply=expect_reply,
            tsn=tsn,
            **kwargs,
        )


(
    TuyaQuirkBuilder("_TZE200_s8gkrkxk", "TS0601")

    # Keep the working native light entity, and replace Color Control with
    # the protocol translator above.
    .replaces(SilvercrestColorCluster)

    # Incoming device brightness -> native ZHA brightness state.
    .tuya_dp(
        dp_id=3,
        ep_attribute=LevelControl.ep_attribute,
        attribute_name=LevelControl.AttributeDefs.current_level.name,
        converter=dp3_to_level,
    )

    # Incoming color temperature -> ZHA color-temperature state.
    .tuya_dp(
        dp_id=4,
        ep_attribute=Color.ep_attribute,
        attribute_name=Color.AttributeDefs.color_temperature.name,
        converter=dp4_to_mired,
    )

    # Incoming HSB string updates x, y and brightness together.
    .tuya_dp_multi(
        dp_id=5,
        attribute_mapping=[
            DPToAttributeMapping(
                Color.ep_attribute,
                Color.AttributeDefs.current_x.name,
                converter=dp5_to_x,
            ),
            DPToAttributeMapping(
                Color.ep_attribute,
                Color.AttributeDefs.current_y.name,
                converter=dp5_to_y,
            ),
            DPToAttributeMapping(
                LevelControl.ep_attribute,
                LevelControl.AttributeDefs.current_level.name,
                converter=dp5_to_level,
            ),
        ],
    )

    # DP6 is not a plain enum on the wire; it is an ASCII effect structure.
    # Present just the effect ID to HA as a select and retain a neutral speed
    # on writes.
    .tuya_dp_attribute(
        dp_id=6,
        attribute_name="string_effect",
        type=SilvercrestEffect,
        access=(
            foundation.ZCLAttributeAccess.Read
            | foundation.ZCLAttributeAccess.Write
            | foundation.ZCLAttributeAccess.Report
        ),
        converter=dp6_to_effect,
        dp_converter=effect_to_dp6,
    )
    .enum(
        attribute_name="string_effect",
        enum_class=SilvercrestEffect,
        cluster_id=0xEF00,
        endpoint_id=1,
        entity_type=EntityType.STANDARD,
        translation_key="string_effect",
        fallback_name="String effect",
    )
    .enum(
        attribute_name="string_color_palette",
        enum_class=SilvercrestColorPalette,
        cluster_id=Color.cluster_id,
        endpoint_id=1,
        entity_type=EntityType.STANDARD,
        translation_key="string_color_palette",
        fallback_name="Color palette",
    )

    .add_to_registry()
)
