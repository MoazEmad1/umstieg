# 0023: Routes from Transitous

Status: Accepted · 2027-01-02

## Context
Today a rider has to know which two trips they want to catch. Most people only know where they're going. And when a connection is about to break, the app only names the next trip of the same line.

Both need a journey planner, and I won't write one ([0009](0009-project-positioning.md)). [0018](0018-alternatives-from-the-vbb-api.md) chose VBB's own API. I asked for access on 16 December and haven't heard back. My email from 8 November is open too.

Transitous is a free journey planner run by volunteers, built on the open source router MOTIS. It uses the same VBB timetable and live feed as I do. Open source projects that aren't commercial may use it. They ask for a name, a version and a contact in every request, and for a visible link to their sources. Above roughly 720 route searches a day, or with many users, they want to be asked first. They don't promise that it stays up.

I tried it on 2 January, a Saturday afternoon, with 24 random pairs of Berlin stops:

- Every search got an answer, 149 options with 201 different changes.
- I found both trips of 192 changes in my timetable, by stop, line and planned minute.
- 52 changes are a walk between two stops that the timetable doesn't count as one station. The model has never been trained or tested on those.
- 21 of the 24 pairs had at least one option that's direct or where I can judge every change.
- In 23 routes I pretended that the second trip was missed. In 7 of them another line was faster than waiting for the same one, by 1 to 30 minutes.

## Decision
- A rider can enter a start and a destination, sees the routes from Transitous and taps one. umstieg then watches every change in it. Picking two trips by hand stays.
- Start and destination are stations from my own search. No addresses and no location from the phone.
- My server asks Transitous, not the phone. They see the two stations, the time and my server's address, but nothing about the rider. They keep their logs for up to two days. The contact in the request is the address of this repo.
- I ask for local transport only, and for at least three minutes per change, or the rider's own walk time. Three minutes is also what the model assumes when nothing is listed. Without that, 30% of the changes had only two minutes.
- The list of routes shows how many minutes each change has. A chance comes later, because the engine scores a change from 20 minutes before the first trip arrives.
- Each change gets its own chance. I don't multiply them into one number for the route, because they depend on each other and I haven't tested that.
- For a walk between two stops the app shows the change, but says that it can't judge it yet. Whether the model holds there is a separate experiment.
- When an alert goes out, the server asks for the best way on from the station of the change and puts it into the alert. If there's no answer within three seconds, the alert goes out with the next trip of the same line, as now.
- Later changes of the route are still watched after an alert. Many riders catch the trip anyway, because I warn below 75%.
- At most 600 searches a day for everyone together, and 100 of them are kept for alerts. One phone gets 30 a day. Before the app opens to everyone, I talk to the people behind Transitous.
- One phone can have ten open changes instead of five, because a route can have three or four.

## Alternatives
- Wait for VBB: their API is the official source, and I'd still use it if they answer and it turns out better. But I've waited since November.
- transport.rest: still no terms that say I may use it.
- Run MOTIS myself: no limits and no dependence on others. But my server has about 1.6 GB of memory left, and I haven't measured if it fits. If Transitous stops or becomes too small for this, it's the first thing I'd try.

## Consequences
umstieg depends on a service that can stop any day. Then searching for a route is gone, but picking by hand, watching and alerts go on. It also has to stay open source and free of charge, or I lose the right to use Transitous.

The alert engine doesn't change, so the two live weeks from 9 January aren't affected.
