# The Listening Post

In Home, choose More tools → Listening Post. Try **See a sample trip** to play six fictional stops without putting any of them in your book. A town or state, an optional date and a reading make a postcard. Turn it over for a letter and, on dated cards, a drawing of that night's sky.

On the Night Globe, **Add my stops** makes radio cards. In the travel book each radio card borrows its state’s stamp illustration. The dot on the little map marks a town’s approximate position. A state-only card has no dot. Open the card for the signal picture. The book falls back to that picture if the album is unavailable.

**A parcel from home** is on the Listening Post below the map. Untie the ribbon, pet Fig to turn the tag over, or roll the yarn. Tap the illustration or use the buttons with a keyboard. **Save print** keeps the chosen pose as a PNG without trip details. The parcel works with an empty book and with animation paused. It has no effect on your progress.

## My travels

In HomeHub, open **More tools → My travels**. Inside the game choose **Travel book → My travels**. An empty book shows a fictional year with 42 stops. Choose **Add my stops** for your own places, or go back to **Travel book → Open book or bag** for a previous volume. The example never joins your cards.

The map opens on the latest year with a date. Choose another year, all years or the undated section when available. A star marks a town. A ring means the town appears on more than one date in the selection. State-only cards light the state without placing a star at its capital. Tap a star again to cycle through overlapping entries. The month list also reaches every stop.

A stop groups one place on one calendar date. Three channels in one town on Tuesday make three cards and one letter. Wednesday in the same town gives you another letter, even on the same trip. A link takes you to the previous date there, including across years. A book can’t tell if you left and came back the same day.

Fig has 104 short letters. He deals them in filing order, then starts over. Adding an older stop leaves the letters you already have in place. Removing cards or combining volumes in a different order can change which letter goes where. A book or bag in its original order reproduces the letters. Undated cards have their own section and use no letters.

**Letter & stars** pairs the selected note with the same calculated sky as the postcard. **See print** shows the map for the selection and up to 60 entries per sheet. Each PNG records the places or date shown. Save the sheets you want separately and keep them private. A PNG from this view can’t restore a game. **Travel book → Save bag** keeps progress and up to 500 distinct cards before you close the tab.

## Add past and present stops

In **Listening Post → Night Globe → Add my stops**, put one U.S. town and state on each line. A state alone works. Leave the date off if you don't remember it.

```text
2026-09-14 Chicago, IL
Indiana
Portland, ME
```

Choose **Preview stops**, correct the list and select **Add**. **Travel book → Save bag** keeps a private copy. A repeat of the same postmark counts once. These cards use a listing from the NOAA weather radio directory. Visiting a place does not establish that you heard its transmitter.

### On the road

**Use my location** appears only in the downloaded Field Edition. Tap it to ask the browser for one position. The device may use a network location provider. There is no background watcher or microphone request. Check the date against the device clock, especially across time zones. If the browser blocks location in local files, the manual list and file import still work. A file preview that does not run JavaScript cannot run the game.

### Bring in visits from an iPhone

An optional [TripLibre](https://apps.apple.com/us/app/triplibre-your-trip-diary/id6826907636) diary can collect visits in the background with its own permissions. Night Mail never starts or reads that diary directly. TripLibre 2.2.0 requires you to create the export. Coming home alone won’t deliver it.

1. In TripLibre, choose **Settings → Export for analysis → Create export** for the dates you want. Start with the first arrival, even if the stay continues into a later day.
2. In **Files → On My iPhone → TripLibre → Exports**, open the new folder. Keep it private. The [export](https://github.com/hhtdiary/TripLibre/blob/v2.2.0/App/Screens/SettingsView.swift) includes a complete database even when raw point export is off.
3. On the phone, open **My travels → Open & autosave → Add my stops → Import visits.csv** and choose just that file. In the portable edition, skip the autosave step. The CSV can include coordinates, times, names and notes.
4. Review the suggested towns and dates. **Skip town** omits all dates for one town from this import. Undo the last skip or edit the lines and preview again. Tap **Add** to accept. The CSV stays in the tab. Only the place and day are used to make each radio card.

A Monday afternoon arrival with a Wednesday morning departure gives Monday, Tuesday and Wednesday one letter each in that town. A second town on Wednesday gets its own letter, regardless of distance. A departure exactly at midnight ends on the preceding date. A missing or unusable departure counts the arrival day only. There are no invented stops between visits.

The [2.2.0 export](https://github.com/hhtdiary/TripLibre/blob/v2.2.0/Packages/HHTCore/Sources/HHTCore/Export/Exporter.swift) uses Unix arrival seconds and a time zone. The importer reads `visit_id`, `arrival_ts`, optional `departure_ts`, `tz`, `lat` and `lon` by name. It accepts UTF-8 CSV up to 2 MiB and 2,000 visits. A broken structure blocks the whole file. Invalid visits are counted and skipped. Identical suggestions within a file are folded together.

Suggestions use the existing U.S. state outlines and rounded Census points. The nearest eligible town must be within 8 km including the reported accuracy radius and clearly closer than the runner-up. Otherwise the draft names only the state. A missing state or device accuracy worse than 5 km yields no suggestion. For a device fix, the four cardinal points of its accuracy circle must also land in the same state. Boundaries, coasts and city centers are approximate. Check every line before adding cards.

### What can the device hear?

The [iPhone 16 Pro](https://support.apple.com/en-us/121031) supports dual-frequency satellite positioning. A browser receives a device position and estimated accuracy. It cannot tell which satellites supplied it. To look up an old stop, check [Visited Places](https://support.apple.com/guide/iphone/view-visited-places-iph0c2597c4f/ios) if available, or the [Photos map](https://support.apple.com/guide/iphone/browse-photos-and-videos-by-location-iph390138909/ios), then type the town and day. The game has no access to either history.

The [standard Latitude 7420 wireless card](https://www.dell.com/support/manuals/en-us/latitude-14-7420-2-in-1-laptop/latitude_7420_specs/wireless-module?guid=guid-9268df17-896f-4186-ad5c-ce736e3aab6d&lang=en-us) provides Wi-Fi and Bluetooth. Dell lists satellite positioning with [optional cellular modules](https://www.dell.com/support/manuals/en-us/latitude-14-7420-2-in-1-laptop/latitude_7420_specs/wwan-module?guid=guid-fe6b5d7f-c90d-4ef5-be01-384314d02dd0&lang=en-us). Check the fitted hardware before assuming offline fixes will work. A [browser location provider](https://support.mozilla.org/en-US/kb/does-firefox-share-my-location-websites) may use nearby Wi-Fi networks and an IP address. A successful fix does not prove satellite reception.

Neither path is a radio scanner. The microphone hears sound. Weather radio, ship and aircraft transmissions need suitable receiving hardware for actual reception. A dedicated [trip logger](https://cbgps.com/v2000/index.htm) could record positions independently, but reception inside a bag is uncertain. This version needs no receiver, account or server connection for manual entry and local files in the downloaded game.

## Two ways to carry it

### Signed in on HomeHub

Choose **More tools → My travels → Open & autosave** on each device where you want the private book. If you've already played in this tab, **Combine & autosave** adds this tab's cards and progress to the saved book, keeping the saved order first. Leaving the feature closed makes no requests for private data.

Night Mail saves after you add or remove a card, find a stamp, change your Sorting Car ticket or catch a star. Wait for **Saved on HomeHub** before closing. Reopen the book on another signed-in owner device to continue. **Close private book** returns to a fresh page. It keeps the save on HomeHub. A hidden book is covered until the owner session is checked again.

If a connection fails, keep the tab open and choose **Retry**. If another device saved first, use **Open latest** when offered. If both devices changed the book, first choose **Travel book → Save bag** for a private copy. Reopen the newer book in a fresh tab, preview the backup and check for any cards you intentionally removed before combining.

The direct owner route `/api/owner/night-mail` keeps one versioned bag in `data/night_mail.sqlite3`. The site has no travel history in browser storage. HomeHub gets the approved card codes, including their places, dates and readings, plus the game progress in the bag. Treat it as private. It is separate from the main database and its scheduled backup. Save a bag if you want a second copy.

### Carry a file

Choose **Travel book → Save bag** for an independent backup or before closing the portable game. The JSON holds up to 500 pinned LP1 postmarks, the states where you found Fig, your Sorting Car ticket and the stops you lit on the Night Globe. You can save finds, deliveries or sample stars with an empty book. **Save book** still writes the original card-only JSON. Neither file saves an open letter, an unfinished round, island progress or a sky download.

Choose **Open book or bag** in the other copy. Check the counts and places, then choose **Add to this tab** or **Add to my save**. The game checks the whole file and the 500-card limit before adding anything. Matching items count once. Sample stars are separate from your own visits. Each stop keeps one star for the last track you caught there. Importing a match for the current sky can relight a stop. A different sky cannot undo a current catch. Earlier stars remain in the bag and the globe offers a new pass. A refresh fetches the latest track and cannot request an earlier one. Save a print to keep the view. The short checks in a bag can catch copying mistakes. They offer no secrecy or proof of travel.

From `frontend-svelte`, `npm run build` makes the site and then runs `pack.mjs`. It bundles the same drawing and decoding code, the chart, styles, both scores and the island game into `build/night-mail/post/field-edition.html`. Only the built page offers **Pack for travel**. The saved file opens offline in a current browser with Canvas 2D and gzip DecompressionStream.

In the travel copy, **Signal library → Fetch sky readings** asks for a worldwide 24-hour ISS track ending at the current UTC minute and recent GOES readings. NASA and NOAA see the connection's IP address. The requests omit credentials and referrers and reject redirects. A failed channel keeps its old readings. Refreshes and station file imports last for this tab. Existing cards keep their original values. The hosted build has no sky fetcher. The reference links in both editions open public sites only when followed.

## What's in the chart

This edition ships a fixed snapshot. Trip dates control the almanac. The independent UTC timestamps on readings tell you when the data was collected.

| Layer | Source and interpretation |
| --- | --- |
| Land | [2024 Census places](https://www.census.gov/geographies/reference-files/time-series/geo/gazetteer-files.2024.html) and [cartographic boundaries](https://www.census.gov/geographies/mapping-files/time-series/geo/cartographic-boundary.html). 32,041 places in 50 states and DC, with rounded coordinates and simplified Albers outlines. Alaska and Hawaii use insets. A state-only stop uses its capital for calculations and leaves the town count unchanged. |
| Radio | [NOAA Weather Radio directory](https://www.weather.gov/nwr/). Nearest of 1,028 listed transmitters by distance. Actual reception depends on conditions. |
| Orbit | [NASA SSCWeb](https://sscweb.gsfc.nasa.gov/WebServices/REST/). 1,441 geocentric Earth-fixed ISS positions from 2026-12-27 00:00 through 2026-12-28 00:00 UTC. Highest one-minute sample above the local horizon. No visibility guarantee. |
| Sky | [NOAA SWPC GOES magnetometer](https://www.swpc.noaa.gov/products/goes-magnetometer). Eight consecutive unflagged minute readings from one satellite, ending at 04:20 UTC on December 28. The line is scaled to that set's own range. |
| Air and Sea | [Aviation Weather Center](https://aviationweather.gov/data/api/) METAR cache and [NDBC observations](https://www.ndbc.noaa.gov/data/latest_obs/latest_obs.txt) from December 28 UTC. 3,003 airport and 675 marine reports in or near the US. No reading beyond 150 km. Planes and boats in the drawings are fictional. |
| Rail | [US crossing rhythm](https://railroads.dot.gov/railroad-safety/divisions/crossing-safety-and-trespass-prevention/train-horn-rulequiet-zones) or up to eight presses on the brass key. |
| Almanac | [US Naval Observatory navigation stars](https://aa.usno.navy.mil/data/Nav_Star_Chart) plus Polaris. Approximate sky, day length and Moon illumination for a keepsake. |

The chart is gzipped UTF-8 JSON. Its SHA-256 is `8f3c7db3bba42cbd0a21af8367cd77a381c009b1dbbfed964d4b387d7b071298`. Keep old site and transmitter IDs readable if replacing it. No build step contacts a data provider.

## Sailing a postmark

From More tools, open **Two Knocks** for the story. The atlas includes two towns named Home. The letters and the sisters who send them are fictional. **Today’s crossing** pairs two places with a shared name using the local calendar day. From the Listening Post choose **Sail this card** on a postcard or **Sail route** in the book. The same postmark always sets the same five lights.

Each light is the midpoint between the two boats. After the first send each boat can move one berth at a time. A send has to leave a way to finish. Ask Fig for help, even after taking the wrong turn. Your route decides which of four sights appears at the far shore. The wake book lets you seek a different one. The story works in still mode and with sound off.

The hosted island games continue to remember progress on this browser independently of the private travel book. `night-mail.v1` keeps the original islands and `night-mail.knocks.v1` holds a chapter count and four sight bits. The portable edition can switch between the islands and the post office without losing either session. Closing that tab forgets both. Save a travel bag explicitly. A browser may skip the close warning, especially on mobile.

## Night Watch

Open **Night Watch** in More tools or below the atlas for the six sample signals. For your own trip, start it from a postcard or the travel book. After a story or postcard crossing, choose **Picture → Keep watch with this crossing** to hang the two paths you sailed in the sky. A single card shows the five lights. A book joins the stops in order on the atlas projection, including return visits. Repeated visits at one point use the five lights.

The clock shows the device's local time. Gannet Light has an illustrated day and night. The passing craft come from the cards, with a new picture about once a minute while the watch is open. None of the visitors represent live traffic. Tap the envelope for a letter or **Just the view**. Tap the scene to get the buttons back. Try petting Fig, then knock on the clock twice. Motion is optional. Pausing the picture keeps the hands on time to the minute.

The watch opens over the current page, uses no storage or device controls, and has no network or audio path. It pauses under a letter or when the tab is hidden. Closing it releases the canvas. To check the return trip, open it over an unsaved card, read the note, dismiss both layers and verify the original card is still there.

## A picture you can reopen

Choose **Travel book → Picture book**. With an empty book, **Try a picture book** draws six example stops. Pick a lit building, then **Sail this card**. Tap a building again to step through the rest of its cards. The menu lists every card in the original order.

Both **Save book** (JSON) and **Save private PNG** hold all the postmarks. Keep the original file private. Sending a screenshot or a resized image can destroy some of the lights while still revealing personal details. To reopen, choose **Receive → Travel book or bag** or **Travel book → Open book or bag**, check the preview and add the cards to this tab. **Save map** makes an ordinary route illustration. Keep a crossing WAV for the actual boat moves.

The 2400 × 2400 image carries up to 500 cards in its pixels. The fixed strip below eight buildings says LPB1, the count and a CRC-32 of the ordered JSON, followed by their bitwise inverse. Each card uses the same 160 bits as one radio postcard, here in a 10-column, 16-row apartment. Fill the same apartment on each building before advancing across and down. The route above is drawn in travel date order. The app reads its own completed PNG and compares every card before enabling play or download.

When opening a PNG, the reader checks file size, dimensions, chunk order and checksums, strips ancillary data and reads just the band with the lights. It shows the decoded places for confirmation without displaying the incoming image. The checks can catch damage. They offer no secrecy or proof of travel. The JSON option still works without PNG decoding.

## The Midnight Local

In More tools, choose **Midnight Local** for six sample stops. In your own picture book, pick a building or select a card, then tap the train or **Ride the train**. The line begins at the selected card and continues in trip date order, undated cards last. Returning to the picture selects the right building even if you added the cards out of order.

Each letter starts at a seal on the left. Tap a seal to follow its route, then flip numbered switches to match all four seals on the right. Each switch exchanges two neighbouring paths. **Ask Fig** points out one move on a shortest route from the current board. **Send train** takes you through the landscape. **Window seat** leaves the switches to Fig until you take them back. Rides last eleven seconds per stop. Pause the picture to step through at your own pace. With reduced motion, use **Next stop** to advance.

The signal on a postcard chooses one of six imaginary landscapes. At the last stop, the whole route appears in the sky using the atlas coordinates and insets. **Save sky** keeps the illustration without names, dates or codes. Its shape can still suggest where you have been. Keep the original book to play again. Switch positions and scores last only for this ride.

## The Starling

From More tools or the Listening Post, open **The Starling**. Fly six sample stops from Seattle to Portland, Maine, or let Fig take the controls. To fly your own mail, choose **Fly this card** on a postcard or **Fly route** in your travel book. The airship follows the book's trip order, with undated stops last. The flight plan can start or replay any leg.

- Pick up four letters. Select High, Middle or Low with a button, the approaching seal or the 1, 2 and 3 keys. Fig waits for a match. At a fork, either choice works. The first chooses a visitor and the second changes the sky.
- In **Auto**, Fig manages the line. Cycle it with **L** to try a short line for the sun or a long one for the moon.
- Drag the two knots to bend the wind through the three stars. Use Left and Right to choose a knot, Up and Down to move it, or the two pairs of buttons. **Ask Fig** sets both knots. **Send** delivers the mail.
- **Still turns** starts on for reduced motion. In this mode, picking the right height and line takes the letter. There is no timer.
- Visit every stop to collect the ticket home. The flight log keeps your latest reply from each stop until you leave the airship. Reopen it from **Flight plan**. The ticket is the same keepsake for everyone. **Save sky** makes a picture without names, codes or dates. Recognizable scenery may still give a place away.

Each LP1 postmark determines the order of the pickups and the shape of the wind. The first sample always teaches the same sequence. The landscape samples the great circle between stops, using the chart for coastlines and nearby place counts. Mountain ranges, towns, visitors and weather are illustrations. A visit date sets the Moon. The flight is silent and works offline in the travel copy. It uses no device sensors.

## Fig’s Stamp Album

Open **Stamp album** from the Listening Post for all 50 states and Washington, D.C. A postcard’s **Find Fig** opens that print directly. From the travel book, **Stamp album** starts with the states in this volume. Duplicate visits share a stamp. You can play the full collection without creating a trip.

Tap a print to zoom, drag the detail and tap the cat. **Clue** gives a hint and **Show me** moves the lens near Fig. With the keyboard, press Enter on the stamp and search with the arrow keys. Press Enter again on a detail that reports soft purring. Escape zooms out. A second Escape returns to the postcard, book or map.

**Save stamp** makes a clean 1800 × 1560 illustration. Under **Browse stamps**, choose a group and use **Save sheet** for a poster. A book sheet shows which states are in the book, so consider that before sharing. It leaves out the towns, dates and order.

Finds join your private book when autosave is on. Choose **My pass → Save pass** to keep the original PNG or use **Save bag** in the travel book. Each star and its matching punch along the seam mark a game find. The pilot portrait changes as you collect them. **Open pass** checks the file and adds its finds to the current set. The pass records no trips. It cannot establish travel or authorship.

The reader accepts a single 2160 × 1260 PNG up to 12 MiB. It reuses the picture book’s file checks, keeps only the required chunks and checks both marks in each pair. The game redraws the card from its own art. An incoming portrait never goes on screen. Try reopening a saved pass with the network disconnected, merging a second set, then choosing a damaged copy and switching tabs during import.

## Checking a letter

The picture is sent through a Robot36 audio encoder and recovered from PCM. The 32 × 5 lit windows carry the LP1 postmark with a checksum. The receiver uses the pixels, so the signal needs no file metadata. A valid checksum catches mistakes but can't establish who sent a recording. A normal microphone cannot tune a radio carrier. A suitable receiver can supply a WAV, or try an [ARISS practice file](https://ariss-usa.org/ARISS_SSTV/Fram2Test/).

At the end of a postcard crossing, **Picture → Save crossing as radio WAV** adds one row above the original windows. The left boat's five ternary positions fit in one byte. Subtract them from the five light sums to recover the other boat's positions. The receiver checks this row against the postmark and legal routes. If just that row is damaged the card is still usable. A book stores postmarks, so keep the WAV if you want the exact voyage. The radio sound is data and doesn't need to be played through speakers.

Run `npx --no-install vitest run tests/unit/listeningPost.test.js tests/unit/travelStops.test.js tests/unit/nightGlobe.test.js tests/unit/pictureBook.test.js tests/unit/nightMail.test.js tests/unit/nightMailParcel.test.js tests/unit/nightMailRack.test.js tests/unit/twoKnocks*.test.js tests/unit/nightWatch.test.js tests/unit/midnightLocal.test.js tests/unit/starling.test.js tests/unit/stampAlbum.test.js` in the frontend. In the built site, make a card, save its WAV, open it in the travel copy and compare the recovered code. Also test a disconnected start and a canceled import. Watch a received crossing, take the helm, then return to the original islands. Test the ending twice, with and without motion.
