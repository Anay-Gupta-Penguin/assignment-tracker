# Moto Mouse

Lets the laptop's mouse and keyboard work on a phone that's running the tracker's phone version, when the phone sits between two screens. It works over a USB cable, or over home Wi-Fi when the cable is out.

Only the admin account gets the "Laptop mouse" setting. Everyone else's phone version stays the same.

## Set it up once

1. On the phone, turn on USB debugging: Settings > About phone > tap Build number 7 times, then Developer options > USB debugging.
2. Put this folder on the laptop. Download Google's [Platform-Tools for Windows](https://developer.android.com/tools/releases/platform-tools) and put its `platform-tools` folder inside this one.
3. Plug the phone in with a USB cable that carries data.
4. Double-click `Start Moto Mouse.cmd`. When the phone asks, tick "Always allow" and tap Allow.
5. In the phone version, set Settings > Laptop mouse to On.

## The icon by the clock

There's no window. If the icon is hidden, click the ^ by the clock and drag it out.

- **Blue** is connected, **orange** is still looking for the phone, and **gray with a line** is off.
- Click it to turn Moto Mouse on or off. **Ctrl+Alt+M** does the same, and gets the mouse and keyboard back right away.
- Right-click it for pointer speed, Wi-Fi, Start with Windows, and Quit.
- Something not working? Right-click it > Show details.

## Use it

- Move the mouse from one screen to the other, and it crosses the phone on the way. Hold **Ctrl** while crossing to skip the phone.
- Click a box to type in it. Tab goes to the next box, Enter saves, and Esc stops typing.
- For a date, type the month and day, like `0104`. For a time, type it like `630p`. Scrolling changes both.

## The Deck

A page of buttons on the phone that control the laptop. In the phone version, open Settings > Switch to Deck. **Tracker** at the bottom goes back.

- Tap a button, or click it with the laptop's mouse. Hold a volume button to keep going.
- **Mouse** at the bottom turns the laptop's mouse on or off for this page only. The buttons work either way.
- It needs Moto Mouse on and connected. When it's off, the buttons do nothing.

To change the buttons, right-click the icon by the clock > **Edit deck buttons**, then save. They change on the phone in about a second. Each line is one button:

```
Discord mute = press Ctrl+Shift+M
YouTube = open https://youtube.com
My game = open "C:\Games\game.exe" -windowed
Lock laptop = lock
```

The phone only sends the number of the button that was pressed. What each one does stays in `deck-buttons.txt` on the laptop, and the phone can't see or change it. Windows doesn't let key presses reach programs that were opened as administrator.

## Wi-Fi

- Plug the phone in once with both on the same Wi-Fi. After that, it switches to Wi-Fi by itself a few seconds after the cable comes out.
- If the phone restarts or gets a new address, plug it in once more.
- It only looks for the phone on the network where that was done, so it does nothing at school.
- This turns on Android's debugging over Wi-Fi on the phone. Only laptops the phone has allowed can use it, but older phones don't encrypt it, so keep it to a home network with a password. Unticking "Use Wi-Fi when it's unplugged" closes it, the next time the phone is reached.

## What it can see and save

Mouse movement while it's on and connected, and the keyboard only while you're typing in a box on the phone. It saves its settings, your deck buttons, the phone's Wi-Fi address, which router is home, and a short list of connection messages, all in `%LOCALAPPDATA%\MotoMouse`. Nothing goes over the internet.

Turn off USB debugging on the phone if you stop using this.

## Files

`MotoMouse.cs` is the laptop program. `PhoneRelay.java` runs on the phone while Wi-Fi is in use, and `phone-relay.jar` is the built copy (`build-relay.sh`).
