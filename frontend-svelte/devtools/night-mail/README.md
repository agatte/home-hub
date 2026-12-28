# The Listening Post

In Home, choose More tools → Night Mail → Listening Post. Try **See a sample trip** to play six fictional stops without putting any of them in your book. A town or state, an optional date and a reading make a postcard. Turn it over for a letter and, on dated cards, a drawing of that night's sky.

## Two ways to carry it

The HomeHub page reads its own `chart.gz`. The app never submits a search, a card or a book. There is no account store here. **Save book** writes a local JSON file. **Receive** checks the whole file before offering to add the cards. A volume holds 500 distinct postmarks. A book, code, image or signal can disclose the place and date. Treat all four as private.

From `frontend-svelte`, `npm run build` makes the site and then runs `pack.mjs`. It bundles the same drawing and decoding code, the chart, styles and icons into `build/night-mail/post/field-edition.html`. Only the built page offers **Pack for travel**. The saved file opens offline in a current browser with Canvas 2D and gzip DecompressionStream.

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

## Checking a letter

The picture is sent through a Robot36 audio encoder and recovered from PCM. The 32 × 5 lit windows carry the LP1 postmark with a checksum. The receiver uses the pixels, so the signal needs no file metadata. A valid checksum catches mistakes but can't establish who sent a recording. A normal microphone cannot tune a radio carrier. A suitable receiver can supply a WAV, or try an [ARISS practice file](https://ariss-usa.org/ARISS_SSTV/Fram2Test/).

Run `npx --no-install vitest run tests/unit/listeningPost.test.js tests/unit/nightMail.test.js` in the frontend. In the built site, make a card, save its WAV, open it in the travel copy and compare the recovered code. Also test a disconnected start and a canceled import. The regular Night Mail journey stays separate.
