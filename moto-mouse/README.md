# Moto Mouse

Lets the laptop's mouse and keyboard work on a phone that's running the tracker's phone version, when the phone sits between two screens.

Only the admin account gets the "Laptop mouse" setting. Everyone else's phone version stays the same.

## Set it up once

1. On the phone, turn on USB debugging: Settings > About phone > tap Build number 7 times, then Developer options > USB debugging.
2. Put this folder on the laptop. Download Google's [Platform-Tools for Windows](https://developer.android.com/tools/releases/platform-tools) and put its `platform-tools` folder inside this one.
3. Plug the phone in with a USB cable that carries data, and tap Allow on the phone.
4. Double-click `Start Moto Mouse.cmd`. Its window says what to do if something is missing.
5. In the phone version, set Settings > Laptop mouse to On.

## Use it

- Move the mouse from one screen to the other, and it crosses the phone on the way.
- Click a box to type in it. Tab goes to the next box, Enter saves, and Esc stops typing.
- For a date, type the month and day, like `0104`. For a time, type it like `630p`. Scrolling changes both.
- **Ctrl+Alt+M** gets the mouse and keyboard back right away, and turns crossing off or on.
- Hold **Ctrl** while crossing to skip the phone.
- To change the pointer's speed, open `Start Moto Mouse.cmd` in Notepad and change `SPEED`.

## What it can see

Mouse movement while it's open, and the keyboard only while you're typing in a box on the phone. It saves nothing and doesn't use the internet: it only accepts the phone version's page, on this laptop, over the cable.

Turn off USB debugging on the phone if you stop using this.
