# Home Movies box: a guide for family and staff

This guide is for the people who help: family, friends and care staff. The people watching
never need it. Print it and keep it near the TV.

## About this box

| | |
|---|---|
| Who set it up / who to call | ______________________________ |
| Phone | ______________________________ |
| The TV input the box is on | HDMI ____ |
| The button that brings up Home Movies | ______________________________ |
| Where the box and its power plug are | ______________________________ |
| Who knows the Wi-Fi password | ______________________________ |

## What it is

The "Home Movies" box is a small computer (a Raspberry Pi) behind the TV. It plays the family's
home movies (old VHS tapes, now digital) and a slideshow of family photos. Think of it as a
VCR that never eats tapes:

- It is **always on**. Leave it plugged in. It uses about as much power as a night light.
- It needs **no internet and no subscription** to play movies.
- It **remembers where you stopped** each movie.
- It **starts by itself** after a power cut and goes straight to its menu.
- Nothing on the normal screens can break it, and **BACK always heads home**.

What you will find behind the TV:

- **The box**, with one cable to the TV (HDMI) and a power adapter.
- **The movie drive**: a USB drive plugged into the box. All the movies and photos are on it.
  Leave it plugged in.
- **The remote sensor**, if the box uses its own remote: a small USB box that "sees" the
  remote. It must have a clear view of where people sit.

## Everyday use

The box only needs six buttons: **▲ ▼ ◀ ▶**, **OK** and **BACK**.

![The Home screen](screens/home.png)

The **Home** screen has three big tiles. Move with ◀ ▶ and press OK.

- **Home Movies**: the list of tapes. Pick one with ▲ ▼ and OK. A tape then offers
  **Keep watching** (where you stopped last time), **Start from the beginning**, or one of the
  **events** on the tape (a birthday, a Christmas, ...).
- **Photos**: a slideshow of the family photos. ◀ ▶ go back and forward, OK pauses, BACK goes home.
- **Back to TV**: switches the TV back to cable (or whatever is set up as "TV"). Use it when you
  are done watching.

![A tape and its events](screens/tape.png)

**While a movie plays:**

| Button | What it does |
|---|---|
| OK | Pause / play. The pause screen shows the event that is on. |
| ◀ | Back 10 seconds |
| ▶ | Forward 30 seconds |
| ▲ ▼ | Previous / next event on the tape |
| BACK | Stop. The place is remembered for *Keep watching*. |

A movie started from the middle? That is *Keep watching* doing its job. Press BACK and choose
**Start from the beginning**.

**Getting from cable to Home Movies:** press the button that brings up Home Movies (see
*About this box*), or use the TV's **Input** or **Source** button and pick the box's HDMI input.
The TV may list it by name as **Home Movies**. Home appears, on its first tile.

## The hidden Settings menu

Settings are hidden so nobody wanders into them by accident. You need them to change the
Wi-Fi, to see if everything is OK, or to restart or turn off the box.

**To open Settings:** go to the **Home** screen (press BACK a few times), then press, within
10 seconds:

> **▲ ▲ ▼ ▼ ◀ ▶ ◀ ▶**

It also works on the "Please plug in the movie drive" screen. If nothing happens, press BACK
and try again at a steady pace.

Inside Settings: ▲ ▼ choose, OK opens, BACK goes back (BACK from the left menu leaves Settings).
Settings close by themselves after 5 minutes without a button press, so nobody gets stuck there.

![Settings: Status](screens/settings-status.png)

| Page | What it is for |
|---|---|
| **Status** | A health check. The bar at the top says *Everything looks OK* or *Needs attention: ...*. Read it out when you call for help. |
| **Wi-Fi** | Join a network, or type a new password when the building changes it. |
| **Movie drive** | Where the movies come from. Leave it on **Automatic**. |
| **Remote** | Teach the box a different remote, or go back to the standard buttons. |
| **Slideshow** | How long each photo shows. |
| **Back to TV** | Which TV input the *Back to TV* tile switches to. |
| **Restart** | Restart Home Movies, restart the whole box, or **turn the box off**. Each asks you to confirm with OK (BACK cancels). |

## When something goes wrong

Most problems are fixed by one of these, in this order: **press BACK a few times**, **restart
from Settings**, or **unplug the box's power for 10 seconds and plug it back in**. The box is
back on its Home screen about a minute later. Unplugging is safe; no movies or places are lost
(at most the last minute of where someone stopped).

### The TV shows cable, another input, or "No signal"

The TV is on a different input. Press the button that brings up Home Movies, or use the TV's
**Input / Source** button and choose the box's HDMI input (see *About this box*). If the input
is right but the screen stays black, check that the box's power light is on, then unplug its
power for 10 seconds.

### The remote does nothing

1. **Is the Home Movies screen showing?** The box's remote is ignored while the TV shows
   another input, on purpose: that way the cable remote can't start a movie nobody sees. The one
   exception is the button that brings up Home Movies.
2. **Batteries.** Try fresh ones.
3. **Aim.** Point the remote at the remote sensor (behind or below the TV). Nothing should
   block it. Check the sensor is still plugged into the box.
4. **Try the TV's own remote.** Its arrows, OK and Back often work on the box too.
5. Still nothing: unplug the box's power for 10 seconds.

If the buttons do the **wrong** things (for example after someone taught it a new remote),
open Settings and choose **Remote > Use the standard buttons**.

### "Please plug in the movie drive"

The box can't find the movies. Check the USB drive is pushed firmly into the box (unplug it and
plug it back in). The movies come back by themselves a few seconds later. If not, open Settings
(the code works on this screen), check **Movie drive** is on **Automatic**, then **Restart**.
The drive is only ever read by the box, so unplugging it can't damage it.

### "That movie can't be found" or "Sorry, that movie would not play"

Press BACK and try another movie. If one movie never plays, write down its name and tell the
person who set the box up. If no movie plays, restart from Settings.

### The picture is frozen, or the box doesn't answer

Wait half a minute and press BACK. Then try **Settings > Restart > Restart Home Movies**. If the
buttons do nothing at all, unplug the box's power for 10 seconds.

### No sound, or too loud

The volume belongs to the TV. Use the TV's (or cable) remote's volume and mute buttons.

### The Wi-Fi password changed, or the box moved to a new building

**Movies and photos work without Wi-Fi.** Wi-Fi only lets the person who set the box up check
on it and fix it from afar. To change it: **Settings > Wi-Fi**, pick the network (OK on the one
in use lets you type a new password), then type the password on the on-screen keyboard:
arrows move, OK types a letter, BACK deletes one, then choose **Done ✓**. **Status** then shows
whether the internet works.

### After a power cut

Nothing to do. The box starts by itself when the power comes back and is ready in about a
minute. You may need to switch the TV back to its input.

### Turning it off, or moving it

**Settings > Restart > Turn off the device**, press OK to confirm, wait 15 seconds, then unplug
it. To turn it on again, plug it back in (or press the small button on the box). Just pulling
the plug also works when you can't get into Settings.

## Please don't

- Unplug the movie drive or the remote sensor, unless you are fixing a problem above.
- Put the box in a closed cabinet or on top of something hot. It needs a little air.
- Teach it a new remote or change *Movie drive* or *Back to TV* unless you were asked to.
  (If you do and it goes wrong, *Remote > Use the standard buttons* and *Movie drive >
  Automatic* undo it.)

## Calling for help

Before you call, if you can: open **Settings > Status** and read out the line at the top, or
take a photo of the TV screen with your phone. Say what you pressed just before it went wrong.
