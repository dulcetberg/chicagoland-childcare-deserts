# Chicagoland's Childcare Deserts

How many young kids in the six Chicagoland counties (Cook, DuPage, Kane, Lake, McHenry and Will) live where there isn't enough licensed childcare nearby, measured by tract, by distance, by drive time and by transit.

Write-up: https://bergstromgis.com/work/chicagoland-childcare-deserts.html

A **childcare desert** follows the Center for American Progress definition: a census tract with more than 50 children under 5 and more than 3 of them per licensed slot.

| Finding | |
|---|---|
| Children under 5 / licensed providers / slots | 453,885 / 5,292 / 201,085 |
| Kids under 5 in a desert, slots inside their own tract (the standard method) | 55% |
| Within 3 km, straight line | 31% |
| Within a 10-minute drive / 15-minute drive | 27% / 20% |
| Within 30 minutes by transit | 49% |
| Within a 10-minute drive: Chicago / suburbs | 9% / 35% |
| Middle-income fifth of tracts, 10-minute drive: Chicago / suburbs | 22% / 42% |
| Households with no car living in a 30-minute transit desert: Chicago / suburbs | 8% / 49% |
| Extra slots that would bring every desert tract to 3 kids per slot (10-minute drive) | about 10,700 |

## Data

- **Providers:** Illinois DCFS Sunshine provider lookup, every open daycare center, group home and family home, exported December 14, 2026.
- **Geocoding:** U.S. Census Bureau batch geocoder; centers it can't match get a second try with OpenStreetMap Nominatim. Family and group daycare homes are people's houses: they're geocoded only by the Census geocoder, never mapped as points, and not stored in this repo.
- **Children, income, working parents, households without a car:** American Community Survey 2020-2024 5-year estimates (`B09001`, `B19013`, `B23008`, `B25044`). A free Census API key is read from `~/.census_api_key`.
- **Boundaries:** Census cartographic boundary files (2024 tracts and places); 2020 block populations from TIGERweb.
- **Travel times:** r5py, on an OpenStreetMap extract of the region and CTA, Pace and Metra GTFS schedules for a weekday in December 2026.

The downloads and intermediate files aren't in this repo because of their size. The notebooks fetch them into `data/`.

## How it works

Run the notebooks in order in JupyterLab (Run All). Each one saves what the next one needs.

1. `notebooks/01-childcare-deserts.ipynb` downloads the DCFS provider list, geocodes it, pulls the ACS tables, and counts deserts two ways: slots inside each tract, and a two-step floating catchment (2SFCA) within 3 km, measured from every populated 2020 block. It also breaks the results down by county, Chicago vs suburbs and income, and ranks tracts by how many slots they're short.
2. `notebooks/02-travel-times.ipynb` routes from every block group to every provider by car (10 and 15 minutes, no traffic) and by transit (30 and 45 minutes, leaving 7-8 am), reruns the catchment on travel times, and checks income and households without a car. The full run takes about an hour. It expects the OpenStreetMap extract and GTFS files at the paths set at the top.
3. `make_figures.py` draws the dark figures for the write-up from the saved results.

`.tools/` holds the scripts that generate the notebooks, and `site/` holds the scripts that build the page on bergstromgis.com.

## Caveats

Licensed care only: relatives, neighbors, license-exempt care and pre-K run inside public schools aren't counted, so Chicago's supply in particular is understated. Licensed capacity isn't the same as open seats, and some slots are for school-age kids. Slots aren't split by age, so the gap for infants and toddlers is probably worse. Drive times assume no traffic. Each tract gets one average number.

Map and analysis by Brian Bergstrom.
