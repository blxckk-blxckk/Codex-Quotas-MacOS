# Completion animation artwork

The four source PNGs come from the [Lopaka repository at ccd7e92](https://github.com/sbrin/lopaka/tree/ccd7e9217420ad3651f4d93fcd3de9d26eb1fd80/img). The corresponding bitmap and animation sources are in `source/flipper/*_animation.h`. The README GIFs are renders of those animation sources.

- **Failed** uses the Gaai icon collection’s `operation_error_15x16.png`. The enlarged export animates the centre X while the border stays stationary.
- **Stopped** uses the Gaai icon collection’s `music_pause_button_15x16.png`. The enlarged export retains the outer circle and draws the changing bars procedurally.
- **Done** uses Flipper Devices’ `check_big_20x17.png` and `Pin_star_7x7.png`. The export enlarges and progressively reveals the check mark and varies the size and timing of the stars.

Lopaka is distributed under [Apache-2.0](Apache-2.0.txt) and credits [Gaai](https://github.com/Gaai) for contributing. The Gaai pack bitmaps above are present in that public repository, with no separate asset licence or NOTICE found there.

The two Done bitmap files match the original bytes in the [GPL-3.0 Flipper Zero firmware](https://github.com/flipperdevices/flipperzero-firmware). The upstream source paths are [assets/icons/NFC/check_big_20x17.png](https://github.com/flipperdevices/flipperzero-firmware/blob/dev/assets/icons/NFC/check_big_20x17.png) and [assets/icons/PIN/Pin_star_7x7.png](https://github.com/flipperdevices/flipperzero-firmware/blob/dev/assets/icons/PIN/Pin_star_7x7.png). The firmware source licence is supplied at the [repository root](../../LICENSE).
