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
- Something not working? Right-click it > Show details. The same text is in `Moto Mouse log.txt`, next to `MotoMouse.exe`, without addresses, the phone's serial number, or your Windows user name, so you can send it to someone.

## Use it

- Move the mouse from one screen to the other, and it crosses the phone on the way. Hold **Ctrl** while crossing to skip the phone.
- Click a box to type in it. Tab goes to the next box, Enter saves, and Esc stops typing.
- For a date, type the month and day, like `0104`. For a time, type it like `630p`. Scrolling changes both.

## Moto Deck

A page of buttons on the phone that control the laptop. In the phone version, open Settings > Switch to Moto Deck. **Tracker** at the bottom goes back.

- Tap a button, or click it with the laptop's mouse. Hold a volume button to keep going.
- **Mouse** at the bottom turns the laptop's mouse on or off for this page only. The buttons work either way.
- It needs Moto Mouse on and connected. When it's off, the buttons do nothing.

To change it, right-click the icon by the clock > **Customize**, or open `MotoMouse.exe` again while it's running. A button can open it too. You can add, remove, and reorder buttons, pick a color and picture for each one, and rename the deck. It changes on the phone when you save.

For a picture of your own, click **Upload** next to Picture. PNG, JPG, GIF, BMP and ICO files work, and square ones with a see-through background look best. Moto Mouse keeps a small copy in `%LOCALAPPDATA%\MotoMouse\pictures`, so the original can be moved or deleted. A color doesn't change your own pictures.

The same list is in `%LOCALAPPDATA%\MotoMouse\deck-buttons.txt`, for changing it by hand. Each line is one button, and saving the file changes the phone too:

```
Discord mute [purple, mic] = press Ctrl+Shift+M
YouTube [red, video] = open https://youtube.com
My game = open "C:\Games\game.exe" -windowed
Lock laptop = lock
Customize = customize
```

The phone only sends the number of the button that was pressed. What each one does stays in `deck-buttons.txt` on the laptop, and the phone can't see or change it. Windows doesn't let key presses reach programs that were opened as administrator.

## Updates

Moto Mouse looks for a new version when it starts and every 6 hours. When there's one, click its message, or right-click the icon > **Install the update**. There's nothing to unzip. Tick **Install updates by itself** to skip the click.

It downloads this folder's files from the project's `main` branch on GitHub, builds them on the laptop, and checks that the new copy starts before switching. If something goes wrong, it keeps the version you have. The last one stays in the `previous` folder.

When changing `MotoMouse.cs`, raise `Version` at the top by one, or older copies won't notice.

## Wi-Fi

- Plug the phone in once with both on the same Wi-Fi. After that, it switches to Wi-Fi by itself a few seconds after the cable comes out.
- If the phone restarts or gets a new address, plug it in once more.
- It only looks for the phone on the network where that was done, so it does nothing at school.
- This turns on Android's debugging over Wi-Fi on the phone. Only laptops the phone has allowed can use it, but older phones don't encrypt it, so keep it to a home network with a password. Unticking "Use Wi-Fi when it's unplugged" closes it, the next time the phone is reached.

## What it can see and save

Mouse movement while it's on and connected, and the keyboard only while you're typing in a box on the phone. It saves its settings, your deck buttons, the phone's Wi-Fi address, and which router is home in `%LOCALAPPDATA%\MotoMouse`, and a short list of messages about how it went in `Moto Mouse log.txt`, next to the program. The only thing it uses the internet for is looking for updates.

Turn off USB debugging on the phone if you stop using this.

## Files

`MotoMouse.cs` is the laptop program. `PhoneRelay.java` runs on the phone while Wi-Fi is in use, and `phone-relay.jar` is the built copy (`build-relay.sh`).
