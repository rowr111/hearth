# How the front door stays safe

The front door is the only part of hearth anyone else can reach. Your own machine is never reachable: hearth reaches out to the front door, to send it what visitors see and to take what is waiting for it, and nothing ever connects to hearth. So the front door takes nothing on trust.

## HTTPS only

A request over plain HTTP is sent to the same address over HTTPS, and every answer tells the browser to come back only over HTTPS, for a year. This covers the front door's own website only, not every site on your domain.

## Only its own pages can send it anything

Logging in, logging out and every form must come from a page on the front door's own address, and forms come only as JSON, which no other site can make a browser send. The cookie a device is logged in by is sent only over HTTPS, never with a form another site sends, and never shown to the page's scripts.

## Links

Each link carries a long random token, and the front door keeps only its hash. Opening a link only shows a button, so a mail or chat app opening it to show a preview logs no one in. A link logs in only on a few devices, and making a new one stops the old one.

## hearth's requests are signed

Everything hearth sends the front door is signed with a secret only the two share, and is taken once, within five minutes of being sent. hearth packs what it sends into letters and digits alone, so a web firewall your host keeps in front of your site, which might take the app's code in it for an attack, can stay on.

## Your forms are signed on your own devices

Each device you use the front door from is paired once, with a code from hearth. As it pairs, the device makes a key of its own, which its browser keeps for the front door alone and never lets any script read back. hearth keeps only the key's public half, which can check a signature but not make one. Every form you send from the device is signed with its key, and hearth refuses a form it cannot check, and takes each only once, within ten minutes of its signing.

So someone who gets hold of your login can see what you see there, but cannot act as you. Even a copy of hearth's data, such as a backup, cannot sign as you. This is no guard against your host itself, though: a front door changed to serve a different app could have your device sign what it wants while you visit.

## Trying too often is slowed down

Logging in with a link, and a friend's notes and gifts, are limited to a few tries from one network address in a few minutes. A friend's notes and gifts are counted at the front door, before anything reaches hearth, and hearth counts them again. No device, yours included, can have more than a few dozen things waiting for hearth at once.

## Nothing that goes wrong is shown

A visitor sees only that something failed. What went wrong goes in a short log in the front door's own folder, a line or so at a time, moved aside once it grows past a megabyte, so it stays small whatever happens.

## What it keeps is out of reach

Only two files sit in the website's folder. The front door's code, its settings, its database and what hearth sends it are in a folder of its own beside it, which no request can reach.

## hearth checks again

What comes in at the front door is done by hearth as your own pages would do it, with the same checks: a friend's note is checked before your creature sees it, and refused with a reason if it cannot be left. Each is done once, even if hearth stops partway.
