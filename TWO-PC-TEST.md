# The first evening on two PCs

This is the test that nobody can do alone. It takes about an hour. Until it's done, a shared race with F1 Co-op isn't proven.

**Host** is whoever starts the career. **Friend** is the other one.

## Before

| | Host | Friend |
|---|---|---|
| 1 | Update F1 25 in Steam, and start and close it once | The same |
| 2 | Open **F1 Co-op.cmd** and choose **Start career**, first season **2025** | |
| 3 | Choose **Make the zip for my friend** and send it | Unzip it, open **F1 Co-op.cmd**, choose **Join career** |
| 4 | Wait until it says your friend is online | The same |
| 5 | **Car upgrades**, **What is installed**: F1 25 has to be unchanged | The same |

If you used an older F1 Co-op before, close it with **Quit** first. Both need the same version. Your careers stay.

## Test 1: a lobby with AI

1. Both pick a seat, in different teams.
2. Both start F1 25 from F1 Co-op. Telemetry has to say it's on.
3. Host: open a private multiplayer lobby with the 2025 cars, short qualifying and a short race, at the circuit F1 Co-op names. Realistic performance. Fill it with AI. Invite your friend.
4. Both: take the car that F1 Co-op names. **Before you start** has to say that the lobby is right so far. Write down what else it says.
5. Drive qualifying and the race to the flag, and wait on the results screen each time.

**Passed when** both sessions count by themselves, and the order in F1 Co-op is the game's, also for the AI teams.

## Test 2: an old season

The same with a new career that starts in **2018**. Take the cars that F1 Co-op names. **Passed when** the result shows the drivers of 2018, each in the car from the list on the Car upgrades page.

## Test 3: things that go wrong

1. In a race, press **Restart race** and let the other say yes. Both games close and start again, and nothing counts.
2. Friend: close F1 Co-op during a race, and open it after the flag. You type in or accept the result.
3. Host: turn off the internet for a minute, then on again. Both are online again by themselves.

## Test 4: LAN, only if you like

F1 25 has its own LAN mode. Nobody could tell us if it takes AI cars or works between two homes. In the same house, just try it. Between two homes you both need [Tailscale](https://tailscale.com/), which is free for this. One hosts a LAN game, and the other joins with the host's Tailscale address. Write down if AI cars are possible, and if F1 Co-op gets the result.

## After

Both: **Settings**, **Make a report**. It puts a zip on your desktop, without your names or addresses. One of you puts both zips in the **F1 Co-op** folder, opens a terminal there and runs:

```powershell
.\runtime\python.exe -m coop.evidence "F1 Co-op report (host).zip" "F1 Co-op report (guest).zip"
```

It has to say **both PCs raced it together, same result** for each race. That line, from a real race, is the proof that [STATUS.md](STATUS.md) still misses.
