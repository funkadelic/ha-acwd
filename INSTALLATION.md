# Installation Guide

Requires Home Assistant 2026.3.0 or newer, whichever installation method you use.

## Quick Install (Easiest Method)

The fastest way to install is the "My Home Assistant" link:

[![Open your Home Assistant instance and open a repository inside the Home Assistant Community Store.](https://my.home-assistant.io/badges/hacs_repository.svg)](https://my.home-assistant.io/redirect/hacs_repository/?owner=funkadelic&repository=ha-acwd&category=integration)

Click the badge above, and it will:

1. Open the Marketplace (or HACS on Home Assistant before 2026.11) in your Home Assistant instance
2. Navigate to the ACWD Water Usage integration
3. Allow you to download and install with one click

With the Marketplace, the setup flow opens right after install, with no restart. With HACS, restart Home Assistant and proceed to [Configuration](#configuration).

## Marketplace or HACS Installation (Alternative Method)

ACWD Water Usage is in the default store, so there is no custom repository to add.

### Prerequisites

- Home Assistant 2026.3.0 or newer
- On Home Assistant before 2026.11, HACS installed

### Steps

1. **Install the Integration**
   - On Home Assistant 2026.11 and later, go to **Settings → Marketplace**, search for "ACWD Water Usage", open it, and select **Install**. The setup flow opens right away, with no restart.
   - On older versions, open HACS from the sidebar, search for "ACWD Water Usage", open it, select **Download**, then restart Home Assistant

2. **Proceed to Configuration** (see below)

## Configuration

If the Marketplace already opened the setup flow, skip to step 4. Otherwise:

1. Go to **Settings → Devices & Services**
2. Click **"+ Add Integration"**
3. Search for **"ACWD Water Usage"**
4. Enter your ACWD portal credentials (saved in Home Assistant's integration settings):
   - **Email Address**: Your ACWD portal email address
   - **Password**: Your ACWD portal password
5. Click **"Submit"**
6. If ACWD asks for a verification code, choose text or email and enter the code you receive. If ACWD has only one of them on file, it sends the code there without asking

## Manual Installation

1. **Download the Integration**

   ```bash
   cd /tmp
   git clone https://github.com/funkadelic/ha-acwd.git
   mkdir -p /config/custom_components
   cp -r ha-acwd/custom_components/acwd /config/custom_components/
   ```

2. **Or Download ZIP**
   - Download `acwd.zip` from the latest release
   - Extract to `/config/custom_components/acwd/`

3. **Restart Home Assistant**

4. **Configure** (see [Configuration](#configuration))

## Energy Dashboard Configuration

After installation, add the hourly water usage and cost statistics to your Energy Dashboard:

1. Go to **Settings → Dashboards → Energy**
2. Under "Water Consumption", click "Add Water Source" (or edit your existing ACWD water source)
3. Select **"ACWD Water Hourly Usage - Meter XXXXXXXXX"** (where XXXXXXXXX is your actual AMI meter number)
4. To track cost, choose **"Use an entity tracking the total costs"** and select **"ACWD Water Hourly Cost - Meter XXXXXXXXX"**. See the README's [Water Cost](README.md#water-cost) section for the rate and what the cost includes.
5. Click "Save"

## Available Entities

The integration creates the following entities:

| Entity | Entity ID | Description | Unit |
|--------|-----------|-------------|------|
| Current Billing Cycle Usage | `sensor.acwd_<account_name>_current_billing_cycle_usage` | Water used in current billing cycle | Gallons |
| Current Billing Cycle Projected | `sensor.acwd_<account_name>_current_billing_cycle_projected` | Projected total for current billing cycle | Gallons |
| Last Billing Cycle Usage | `sensor.acwd_<account_name>_last_billing_cycle_usage` | Previous billing cycle usage | Gallons |
| Average Usage | `sensor.acwd_<account_name>_average_usage` | Historical average per billing cycle | Gallons |
| Highest Usage Ever | `sensor.acwd_<account_name>_highest_usage_ever` | Peak usage record | Gallons |

`<account_name>` is the name on your ACWD account, lowercased with spaces as underscores. Home Assistant sets entity IDs when the integration is first added and keeps them through upgrades, so older installs can have IDs with older names, such as `..._current_cycle_usage`. Find yours under **Settings → Devices & services → Entities** by searching for ACWD.

It also stores these long-term statistics:

| Statistic | Created by | Unit |
|-----------|------------|------|
| ACWD Water Hourly Usage - Meter xxxxxxxxx | Hourly updates and the hourly import service | Gallons |
| ACWD Water Hourly Cost - Meter xxxxxxxxx | Hourly updates and the hourly import service (see the README's [Water Cost](README.md#water-cost)) | US dollars |
| ACWD Water 15-Min Usage - Meter xxxxxxxxx | The hourly import service with 15-minute granularity | Gallons |
| ACWD Water Daily Usage - Meter xxxxxxxxx | The daily import service | Gallons |

## Granular Hourly Data

The integration imports hourly water usage into Home Assistant's long-term statistics. The Energy Dashboard shows it broken down by hour, following ACWD's batch update schedule.

### How It Works

1. On first setup or after a restart, the integration imports yesterday's complete hourly data. If the ACWD portal fails to answer, it tries again on the next hourly update, even after noon. If ACWD answers with no data for yesterday, it stops trying.
2. Every hour, it checks for new data and imports whatever ACWD has released.
3. Between midnight and noon, it re-imports yesterday's data to pick up its final hours, which become available around 8 AM.
4. The hourly data appears in the Energy Dashboard, broken down by hour.
5. Usage is stored in Home Assistant's statistics database, separate from regular sensor states.
6. Re-importing an hour replaces the old value instead of adding a duplicate. When a re-imported day's total changes, the totals of the days after it move by the same amount, so the running total has no jump.
7. Running usage totals carry over from one day to the next.

### ACWD Data Update Schedule

On weekdays, ACWD releases water usage data in 4 batches per day, each within a 1-hour window:

- **7:00-8:00 AM** - Yesterday's final 3 hours (9 PM - midnight) + Today's first 8 hours (midnight - 7 AM)
- **12:00-1:00 PM** - Today's next 5 hours (8 AM - 12 PM)
- **5:00-6:00 PM** - Today's next 5 hours (1 PM - 5 PM)
- **8:00-9:00 PM** - Today's next 3 hours (6 PM - 8 PM)
- Each day's data arrives in 4 batches totaling 21 hours (midnight - 8 PM)
- The final 3 hours (9 PM - midnight) appear the next morning at 7-8 AM
- Yesterday's complete 24-hour usage is typically available by 8 AM

**Example:** At 3 PM Tuesday, you'll see Monday's complete 24 hours + Tuesday's first 13 hours (midnight - noon). Tuesday's 9 PM - midnight won't appear until Wednesday morning at 7-8 AM.

On weekends, there are only 2 batches:

- **7:00-8:00 AM** - Yesterday's final hours + Today's first 8 hours (midnight - 7 AM)
- **Around 7:00 PM** - Today's next 12 hours (8 AM - 7 PM)
- Nothing arrives between them, so Saturday and Sunday afternoons stay empty until evening
- The final 4 hours (8 PM - midnight) appear the next morning at 7-8 AM

### Manual Data Import Services

You can manually import historical data using Home Assistant services:

#### Import Hourly Data

Service: `acwd.import_hourly_data`

Import hourly or 15-minute interval data for a specific date.

**Parameters:**

- `date`: Date to import (YYYY-MM-DD format, must be before today)
- `granularity`: Choose `hourly` (default) or `quarter_hourly` (15-minute intervals)

**Example:**

```yaml
service: acwd.import_hourly_data
data:
  date: "2025-12-01"
  granularity: "hourly"
```

**Note on 15-Minute Data:**

ACWD provides 15-minute interval data (`granularity: "quarter_hourly"`), but the Energy Dashboard shows hourly totals at most. The 15-minute data is useful for:

- Custom Lovelace cards that use statistics data directly
- Automations detecting short-duration high-usage events
- Analysis through the statistics database

Most users only need hourly data.

#### Import Daily Data

Service: `acwd.import_daily_data`

Import daily summary data for a date range.

**Parameters:**

- `start_date`: Start date (YYYY-MM-DD)
- `end_date`: End date (YYYY-MM-DD)

**Example:**

```yaml
service: acwd.import_daily_data
data:
  start_date: "2025-11-01"
  end_date: "2025-11-30"
```

### Viewing Hourly Data

1. Go to **Settings → Dashboards → Energy**
2. Click on the **Water** tab
3. Select a specific date to see water usage for each hour of that day

## Troubleshooting

### Integration not appearing

- Ensure you've restarted Home Assistant after installation
- Check logs in Settings → System → Logs

### Login fails

- Verify credentials at <https://portal.acwd.org/portal/>
- Ensure your account is active
- After several failed login attempts, the ACWD portal will temporarily lock your account. You'll need to wait a few hours before trying to log in again

### Repairs says your authentication has expired

ACWD asks for a one-time verification code when the integration signs in. The integration keeps its session open between updates, so you only need a new code when that session ends, for example after Home Assistant has been off for a while. The same card appears if ACWD rejects the saved password, for example after you change it on the ACWD portal.

1. Open the card in **Settings → Repairs** (or the notice on the ACWD Water Usage integration)
2. Click **"Submit"**. If your ACWD password changed, enter the new one when asked
3. If asked, choose whether ACWD sends the code by text or email
4. Enter the code. If you mistype it, enter it again. If it expires, you are taken back to the first screen to request a new one

Imports resume right away, filling in yesterday's hours and the hours ACWD has released so far today. To fill in older days, use the `acwd.import_hourly_data` service.

### No data showing

- ACWD releases data in batches 4 times per weekday and twice per weekend day (see schedule above)
- Data for current time may not be available yet depending on batch schedule
- Check integration logs for "Latest available data" messages
- Wait up to 1 hour for next automatic import
- Check integration logs for errors

## Update Frequency

The integration checks for new data every hour, so each ACWD batch is imported within an hour of its release and yesterday's complete data is usually in by 8 AM.

## Removing the Integration

1. Go to **Settings → Devices & Services → ACWD Water Usage**, open the three-dot menu on the entry and select **Delete**. This removes its sensors and device. If you added more than one ACWD account, delete each entry; stop here to remove only one account
2. To uninstall the files, open the Marketplace or HACS, find **ACWD Water Usage** and uninstall it, then restart Home Assistant. For a manual install, delete `custom_components/acwd` and restart. Delete every entry first, because the Marketplace will not uninstall while one remains and a remaining entry fails to load once the files are gone

The imported usage statistics (hourly, 15-minute and daily) and the cost history stay in Home Assistant's long-term statistics after removal.

## Support

For issues, please open a GitHub issue at:
<https://github.com/funkadelic/ha-acwd/issues>
