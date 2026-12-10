[![Build][build-badge]][build-link]
[![Codecov][coverage-badge]][coverage-link]
[![Release][release-badge]][release-link]
[![HACS][hacs-badge]][hacs-link]
[![Home Assistant][ha-badge]][ha-link]

# ha-acwd

ACWD Water Usage Integration for Home Assistant

**ha-acwd** imports your Alameda County Water District (ACWD) water usage into Home Assistant, including hourly usage for the Energy Dashboard. Install it from the Marketplace (HACS on Home Assistant before 2026.11).

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=funkadelic&repository=ha-acwd&category=integration)

## Background

After ACWD deployed [AMI (Advanced Metering Infrastructure) smart meters](https://en.wikipedia.org/wiki/Smart_meter#Advanced_metering_infrastructure), third-party solutions like Flume Water lost direct access to real-time water usage data. This integration imports hourly water usage directly from the ACWD portal instead.

**What you get:**

- Hourly water usage data in the Energy Dashboard
- Regular updates throughout the day (ACWD updates in batches 4x on weekdays, 2x on weekends)
- Historical statistics and long-term tracking
- Usage arrives in ACWD's daily batches, so it runs a few hours behind rather than live like Flume

![Energy Dashboard Water Consumption](images/ha_energy_dashboard_water_consumption_graph.png)

## Quick Start

1. **Install via the Marketplace or HACS** (see [INSTALLATION.md](INSTALLATION.md) for detailed instructions)
2. **Add Integration**: the Marketplace opens the setup flow right after install; with HACS, restart Home Assistant and add it in Settings → Devices & Services
3. **Enter your ACWD portal credentials** (saved in Home Assistant's integration settings), then the verification code ACWD sends by text or email. When ACWD asks for a new code later, it goes to the channel you last picked, and you are asked again if sending there fails; to switch between text and email, use **Configure** on the integration
4. **Add to Energy Dashboard** - Use the "ACWD Water Hourly Usage - Meter xxxxxxxxx" statistic for consumption and "ACWD Water Hourly Cost - Meter xxxxxxxxx" for cost (see [Water Cost](#water-cost))

## Available Entities

| Entity | Entity ID | Description | Unit |
| ------ | --------- | ----------- | ---- |
| Current Billing Cycle Usage | `sensor.acwd_<account_name>_current_billing_cycle_usage` | Water used in current billing cycle | Gallons |
| Current Billing Cycle Projected | `sensor.acwd_<account_name>_current_billing_cycle_projected` | Projected total for current billing cycle | Gallons |
| Last Billing Cycle Usage | `sensor.acwd_<account_name>_last_billing_cycle_usage` | Previous billing cycle usage | Gallons |
| Average Usage | `sensor.acwd_<account_name>_average_usage` | Historical average per billing cycle | Gallons |
| Highest Usage Ever | `sensor.acwd_<account_name>_highest_usage_ever` | Peak usage record | Gallons |

`<account_name>` is the name on your ACWD account, lowercased with spaces as underscores. Home Assistant sets entity IDs when the integration is first added and keeps them through upgrades, so older installs can have IDs with older names, such as `..._current_cycle_usage`. Find yours under **Settings → Devices & services → Entities** by searching for ACWD.

The integration updates every hour and imports hourly water usage for the Energy Dashboard.

It also stores these long-term statistics:

| Statistic | Created by | Unit |
| --------- | ---------- | ---- |
| ACWD Water Hourly Usage - Meter xxxxxxxxx | Hourly updates and the hourly import service | Gallons |
| ACWD Water Hourly Cost - Meter xxxxxxxxx | Hourly updates and the hourly import service (see [Water Cost](#water-cost)) | US dollars |
| ACWD Water 15-Min Usage - Meter xxxxxxxxx | The hourly import service with 15-minute granularity | Gallons |
| ACWD Water Daily Usage - Meter xxxxxxxxx | The daily import service | Gallons |

## Water Cost

Alongside usage, the integration imports an hourly cost statistic, **ACWD Water Hourly Cost - Meter xxxxxxxxx**. Each hour's cost is its usage in ACWD billing units (1 unit = 748 gallons) times your rate. The rate is in US dollars and is not converted, so Home Assistant's currency (in its general settings) should be USD.

The cost covers water use only. It does not include the bi-monthly meter service charge, so it will be lower than the amount you are billed. As of March 1, 2026, that charge is $68.95 for typical residential meters (5/8 and 3/4 inch) and higher for larger meters. ACWD can change it, so check [ACWD's water rates](https://acwd.org/115/Water-Rates) for the current amount.

To show it in the Energy Dashboard:

1. Go to **Settings → Dashboards → Energy** and edit your ACWD water source
2. Choose **Use an entity tracking the total costs**
3. Select **ACWD Water Hourly Cost - Meter xxxxxxxxx**

The rate defaults to $5.38 per unit, ACWD's rate for customers inside the district effective March 1, 2026. Customers outside the district pay more per unit. To change the rate, for example if you are outside the district or a drought surcharge applies, go to **Settings → Devices & Services → ACWD Water Usage → Configure** and enter the new rate per unit. The next hourly update re-prices today's hours. Yesterday's hours are re-priced too when an update runs before noon or the integration starts (a Home Assistant restart or an integration reload), since both re-import yesterday. Older days keep the rate they were imported with.

Cost history starts the day before you install or upgrade.

## Installation

See [INSTALLATION.md](INSTALLATION.md) for complete setup instructions including:

- Marketplace or HACS installation (recommended)
- Manual installation
- Energy Dashboard configuration
- Hourly data import (automatic & manual)
- Troubleshooting
- Removing the integration

## Key Features

- On first setup, imports yesterday's complete hourly data
- Import historical data for any date range with Home Assistant services
- Stores usage in Home Assistant's long-term statistics
- Optional 15-minute data through the manual import service (the Energy Dashboard still shows hourly totals; 15-minute data is for custom cards and automations)
- Re-importing a date replaces the existing hours instead of duplicating them. An hourly import moves the later hourly usage and cost totals with it, and a daily import moves the later daily totals

## Data Availability

On weekdays, ACWD releases usage data in 4 batches per day, each within a 1-hour window:

- **7:00-8:00 AM** - Yesterday's final 3 hours (9 PM - midnight) + Today's first 8 hours (midnight - 7 AM)
- **12:00-1:00 PM** - Today's next 5 hours (8 AM - 12 PM)
- **5:00-6:00 PM** - Today's next 5 hours (1 PM - 5 PM)
- **8:00-9:00 PM** - Today's next 3 hours (6 PM - 8 PM)
- Each day's data arrives in 4 batches totaling 21 hours (midnight - 8 PM)
- The final 3 hours (9 PM - midnight) appear the next morning at 7-8 AM
- Yesterday's complete 24-hour usage is typically available by 8 AM
- The integration checks hourly and automatically imports new data as ACWD releases it
- Example: At 3 PM Tuesday, you'll see Monday's complete 24 hours + Tuesday's first 13 hours (midnight - noon)

On weekends, there are only 2 batches:

- **7:00-8:00 AM** - Yesterday's final hours + Today's first 8 hours (midnight - 7 AM)
- **Around 7:00 PM** - Today's next 12 hours (8 AM - 7 PM)
- Nothing arrives between them, so Saturday and Sunday afternoons stay empty until evening
- The final 4 hours (8 PM - midnight) appear the next morning at 7-8 AM

## Contributing

Bug reports and pull requests are welcome. See [CONTRIBUTING.md](CONTRIBUTING.md) for development setup and guidelines.

## Disclaimer

This is an unofficial tool and is not affiliated with or endorsed by ACWD. Use at your own risk.

[build-badge]: https://github.com/funkadelic/ha-acwd/actions/workflows/tests.yml/badge.svg
[coverage-badge]: https://img.shields.io/codecov/c/github/funkadelic/ha-acwd?logo=codecov
[release-badge]: https://img.shields.io/github/v/release/funkadelic/ha-acwd
[hacs-badge]: https://img.shields.io/badge/HACS-Default-orange
[ha-badge]: https://img.shields.io/badge/Home%20Assistant-2026.3+-blue

[build-link]: https://github.com/funkadelic/ha-acwd/actions/workflows/tests.yml
[coverage-link]: https://codecov.io/gh/funkadelic/ha-acwd
[release-link]: https://github.com/funkadelic/ha-acwd/releases
[hacs-link]: https://hacs.xyz
[ha-link]: https://www.home-assistant.io
