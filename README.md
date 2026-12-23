# ZHA Custom Quirk for Lidl/Melinera HG06467

Custom ZHA quirk for the Lidl/Melinera smart LED string lights
identified as:

-   **Manufacturer:** `_TZE200_s8gkrkxk`
-   **Model:** `TS0601`
-   **Product:** Lidl/Melinera HG06467
-   **Zigbee device type:** `COLOR_DIMMABLE_LIGHT`

This quirk was developed and tested because ZHA detects the device but,
without a quirk, exposes only on/off and brightness even though the
device supports color and effects.

## Tested environment

-   Home Assistant: **2026.12.3**
-   ZHA: **2.5.2**
-   zha-quirks: **2.5.1**
-   Home Assistant OS: **18.5**

The original device signature contains the standard Color Control
cluster `0x0300` and the Tuya manufacturer-specific cluster `0xEF00`.

Without the custom quirk, ZHA reported:

``` text
quirk_applied: false
supported_color_modes:
  - onoff
  - brightness
```

With the quirk installed:

``` text
quirk_applied: true
quirk_class: melinera_hg06467:LidlMelineraHG06467
```

## Implemented features

The current quirk provides:

-   On/off
-   Brightness
-   XY color control
-   Color temperature
-   Tuya effect selection
-   Tuya effect color palette selection (`Color palette` select entity)
-   Incoming brightness updates
-   Incoming color/brightness updates
-   Incoming effect updates

Color selection and the effect selector have been tested successfully
from the Home Assistant UI.

## Tuya datapoints

The device uses the Tuya MCU cluster `0xEF00`.

  ------------------------------------------------------------------------
                            DP Function              Encoding
  ---------------------------- --------------------- ---------------------
                             2 Operating mode        `0` = white, `1` =
                                                     color, `2` = effect

                             3 Brightness            `0..1000`

                             4 Color temperature     `0..1000`

                             5 Color                 12-character
                                                     hexadecimal
                                                     `HHHHSSSSBBBB`

                             6 Effect                Tuya effect string
                                                     containing effect ID,
                                                     speed and optional
                                                     colors
  ------------------------------------------------------------------------

The quirk translates between ZHA's standard light representation and
these proprietary Tuya datapoints.

## Effects

DP6 exposes the following effects:

      ID Effect
  ------ -----------------
    `00` Steady
    `01` Snow
    `02` Rainbow
    `03` Snake
    `04` Twinkle
    `05` Firework
    `06` Horizontal flag
    `07` Waves
    `08` Up/down
    `09` Vintage
    `0a` Fading
    `0b` Collide
    `0c` Strobe
    `0d` Sparkles
    `0e` Carnaval
    `0f` Glow

Effects are currently exposed as a separate Home Assistant `select`
entity named **String effect**.

A second `select` entity named **Color palette** (`string_color_palette`)
lets you choose a color scheme (`Default`, `White_red`, `Red_green`,
`White_blue`, `Warm_gold`, `Red_gold`, `Christmas`) independently of the
16 base effects. Changing **Color palette** switches the device to effect
mode (`DP2 = 2`) and sends the combined `EE + 32 + RRGGBB...` DP6
payload, repeating the palette colors to match the number of color slots
each effect supports:

-   **0 colors:** `Rainbow`
-   **1 color:** `Steady`, `Snow`, `Vintage`, `Fading`, `Collide` (uses
    the first palette color)
-   **2 colors:** `Twinkle`, `Firework`, `Updown`
-   **3 colors:** `Horizontal flag`, `Waves`, `Sparkles`
-   **5 colors:** `Strobe`
-   **6 colors:** `Snake`, `Carnaval`, `Glow`

When an effect is selected, the quirk writes a neutral fixed effect
speed (`50%` / `32`). Effect-speed control is not currently exposed as a
separate entity.

## Installation

Create a directory for local ZHA quirks if it does not already exist:

``` text
/config/custom_zha_quirks/
```

Copy the quirk to:

``` text
/config/custom_zha_quirks/melinera_hg06467.py
```

Configure ZHA in `configuration.yaml`:

``` yaml
zha:
  enable_quirks: true
  custom_quirks_path: /config/custom_zha_quirks/
```

Restart Home Assistant Core:

``` bash
ha core restart
```

After the restart, download the ZHA device diagnostics and verify that
the custom quirk has been applied:

``` text
quirk_applied: true
quirk_class: melinera_hg06467:LidlMelineraHG06467
```


## Known limitations

-   Effect speed is currently fixed when selecting an effect.
-   Effects are exposed as a separate `select` entity rather than as the
    native Home Assistant light `effect` property.
-   Color-space round trips can introduce small differences between the
    selected and reported color.
-   The quirk has so far been tested on `_TZE200_s8gkrkxk / TS0601`;
    other TS0601 variants should not be assumed compatible.


## Files

The working quirk version used during testing is `melinera_hg06467.py`.

## Status

The quirk is currently experimental but functional in the tested
environment. Color control and Tuya effects work from the Home Assistant
UI. Further changes should preferably be driven by reproducible device
behavior rather than protocol assumptions.
