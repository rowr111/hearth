# Set up the front door

The front door is the website anyone outside visits: a small site of plain PHP, in hearth's `frontdoor` folder, that runs on a web host of your own. hearth sends it what visitors see while it runs, and takes what friends leave there, so no one ever reaches your machine.

## Try it on your own machine first

This needs PHP 8.3 or newer on your machine: `php` on the PATH, or `HEARTH_PHP` in `.env` set to its command.

1. Start the front door:

   ```shell
   uv run --env-file .env hearth front-door serve
   ```

2. In another terminal, start hearth and have it send the front door what visitors see:

   ```shell
   uv run --env-file .env hearth run --front-door http://127.0.0.1:8780
   ```

3. Open <http://127.0.0.1:8780/>. It says the town is opening soon until hearth has sent it something, then shows the public view.
4. To log in as yourself, make your link:

   ```shell
   uv run --env-file .env hearth front-door owner-link
   ```

   Open the link it prints and press the button. You now see your own pages there, as on <http://127.0.0.1:8765/>.

## Put it on your host

1. On your host, make a website with HTTPS on, and a shell user that can log in with SSH, with your SSH key added (`ssh-keygen`, then add the `.pub` file to the host's `~/.ssh/authorized_keys`). `ssh user@host` should log in without a password.
2. In `.env`, set:
   - `HEARTH_FRONT_DOOR_LOGIN`: that `user@host`
   - `HEARTH_FRONT_DOOR_WEB`: the website's folder, from the user's home folder
   - `HEARTH_FRONT_DOOR_ADDRESS`: the website's address, such as `https://example.org`
   - `HEARTH_FRONT_DOOR_PHP`: the host's PHP command, if plain `php` is not the version the website runs (some hosts have one per version, such as `/usr/local/php86/bin/php`)
   - `HEARTH_FRONT_DOOR_FOLDER`: only if the front door's own folder, beside the website's, should not be called `frontdoor`
3. Deploy it:

   ```shell
   uv run --env-file .env hearth front-door deploy
   ```

   It ends by printing the version deployed, as the front door gives it.
4. In `.env`, set `HEARTH_FRONT_DOOR_URL` to the website's address too, so hearth sends it what visitors see on every run, and restart hearth.
5. Give the front door hearth's secret, which signs everything hearth sends it. It is in `data/front-door-secret` on hearth's machine, made the first time hearth ran with a front door. On the host, open `config.php` in the front door's folder (over SSH, with an editor such as `nano`), and put the secret between the quotes of its `'secret'` line. Until then, the front door takes nothing from hearth. Keep the secret to yourself.
6. Open your website. Within a few seconds it shows your town.

## Log in as yourself

```shell
uv run --env-file .env hearth front-door owner-link --host
```

It prints your link, only this once, so keep it. Open it on your phone or computer, and press the button to log in on that device for a year. It logs in on up to two devices; making a new link stops the old one and logs out every device it logged in.

Logged in, you see your own pages there, as on your machine, but the front door takes your forms only from a device you have paired: see [Pair your devices](pair-your-devices.md).

## Deploy it again

After updating hearth, deploy the front door again. Deploying never touches its settings (`config.php`) or what it keeps (its `data` folder).
