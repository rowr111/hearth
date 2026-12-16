# Pair your devices

The front door takes your forms (notes, gifts, invites) only from a device you have paired, so no one else can act as you there, even logged in with your link.

## Pair a device

1. On the machine hearth runs on, make a code for the device, with a name to know it by:

   ```shell
   uv run --env-file .env hearth front-door pair-device phone
   ```

   It prints a code, good for ten minutes.
2. On the device, log in at the front door with your link, and open **Friends**.
3. Type the code into the **This device** card, and press **Pair this device**. The card then says the device is paired, by the name you gave it.

Do this once for each device you use there. A code pairs one device, once.

The device's key is kept by that browser, for the front door alone. Clearing the browser's data for the site forgets it, as does closing a private window, and the device then needs pairing again: forget the old one first, or give it another name.

## See your devices

```shell
uv run --env-file .env hearth front-door devices
```

It lists each paired device, with when it was paired and last used, and any code still waiting to be typed in.

## Forget a device

If a device is lost, forget it, so nothing from it is taken again:

```shell
uv run --env-file .env hearth front-door forget-device phone
```
