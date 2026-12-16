# Invite friends

Invited friends log in at the front door with a link of their own, and can write to your creature and leave it gifts. Anyone else can only watch.

## Invite someone

Invites are made only at the front door, from a device you have [paired](pair-your-devices.md):

1. Log in at the front door with your link, and open **Friends**.
2. Under **Invite a friend**, type the username they are to have, and press **Make an invite**.
3. Their link is shown only now, with a button to copy it. Send it to them yourself.

Their link logs in on up to three of their devices. The front door's page at `/logging-in` tells them how logging in works, in their language.

## Give someone a new link

If a friend loses their link, press **New link** beside their name on **Friends**, at the front door. The old link stops working, and the devices it logged in stay logged in. **New link, and log out** logs those devices out too.

## Revoke an invite

Press **Revoke invite** beside their name on **Friends**, at the front door or on your own machine. This is for good: it takes down everything they wrote and every reply to them, your creature forgets what it remembered of them, and they are logged out within a second or two.

## Set how much friends can leave

Each friend may leave three notes and two gifts in any 24 hours. To change that, set `HEARTH_FRIEND_NOTES_A_DAY` and `HEARTH_FRIEND_GIFTS_A_DAY` in `.env` (from 1 to 100), and restart hearth. You have no limit.

Every friend's note is checked by the model before your creature can find it, and one that does not suit a town anyone might be watching is not passed on. See [Who sees what](../../explanation/who-sees-what.md).
