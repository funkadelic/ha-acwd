# Testing Guide

This document describes how to test the ACWD integration locally before deploying to Home Assistant.

## Prerequisites

- Python 3.14.2 or newer (required by test framework)
- ACWD portal account credentials
- A virtual environment (see [CONTRIBUTING.md](CONTRIBUTING.md) for setup)
- Required packages: `requests`, `beautifulsoup4`

Install dependencies (with your virtual environment activated):

```bash
pip install requests beautifulsoup4
```

## Running Tests

The `test_login.py` script tests the ACWD API client's login functionality and session management.

### Option 1: Environment Variables (Recommended)

Set your credentials as environment variables:

**Windows (cmd):**

```cmd
set ACWD_USERNAME=your_email@example.com
set ACWD_PASSWORD=your_password
python test_login.py
```

**Windows (PowerShell):**

```powershell
$env:ACWD_USERNAME="your_email@example.com"
$env:ACWD_PASSWORD="your_password"
python test_login.py
```

**Linux/Mac:**

```bash
export ACWD_USERNAME="your_email@example.com"
export ACWD_PASSWORD="your_password"
python test_login.py
```

### Option 2: Command-Line Arguments

```bash
python test_login.py your_email@example.com your_password
```

### Option 3: Interactive Prompt

Simply run the script and enter credentials when prompted:

```bash
python test_login.py
```

### Accounts that require a verification code

If the portal asks for a one-time code, the script asks whether to send it by SMS or email (it does not ask when only one is offered), sends the code, and asks you to enter it. You get three tries, then the script stops so the portal does not lock the account. The script logs in once per run, so every run asks for a new code. Run it from a terminal: if standard input is closed (EOF), it stops instead of waiting for a code.

## What the Tests Do

The test suite performs three tests:

1. **Reused Session** - Tests fetching data from multiple days using a single session. This validates that the session management works correctly for the coordinator's continuous polling.

2. **Hourly Data Conversion** - Shows the actual hourly water usage data as it would be imported into Home Assistant's statistics database. Displays usage by hour, cumulative totals, and daily summaries.

3. **Cumulative Sum Across Days** - Validates that cumulative sums are correctly calculated across day boundaries, preventing negative values at midnight. This test ensures yesterday's final sum is properly used as the baseline for today's first hour.

The script logs in once and all tests share that session.

All tests must pass for the integration to work correctly.

## Expected Output

```bash
============================================================
ACWD API Login Test Suite
============================================================
Using credentials from environment variables
[PASS] Login successful

============================================================
Test 1: Reused Session
============================================================

  Fetching data for 2025-12-03...
    [PASS] Retrieved 24 hourly records
  Fetching data for 2025-12-02...
    [PASS] Retrieved 24 hourly records
  Fetching data for 2025-12-01...
    [PASS] Retrieved 24 hourly records

[PASS] Reused session test succeeded

============================================================
Test 2: Hourly Data Conversion
============================================================
Fetching hourly data for: 2025-12-09

Hourly Usage Breakdown (as stored in Home Assistant):
  Hour         Gallons         Cumulative
  ----------------------------------------
  00:00        2.17            2.17
  01:00        2.69            4.86
  02:00        4.11            8.97
  ...
  23:00        3.82            172.34
  ========================================

  Daily Total: 172.34 gallons (24 hours)
  Average per hour: 7.18 gallons

  This is stored in HA as statistic: acwd:<meter_number>_hourly_usage

[PASS] Hourly data conversion test succeeded

============================================================
Test 3: Cumulative Sum Across Days
============================================================

1. Fetching YESTERDAY (2025-12-09) data...
   Yesterday total: 172.34 gallons (24 hours)
   Yesterday final cumulative sum: 172.34 gallons

2. Fetching TODAY (2025-12-10) data...

3. Calculating today's cumulative sum starting from yesterday's final sum...
   Baseline (yesterday final): 172.34 gallons

   Hour         Usage (gal)     Cumulative (gal)
   ---------------------------------------------
   00:00        3.89            176.23
   01:00        2.54            178.77
   ...

4. Validating cumulative sum calculations...
   ✅ PASS: First hour cumulative is positive (176.23 gallons)
   ✅ PASS: First hour matches yesterday final + first hour usage
      (172.34 + 3.89 = 176.23)
   ✅ PASS: Final cumulative matches expected
      (172.34 + 46.81 = 219.15)

[PASS] Cumulative sum across days validated successfully!

============================================================
Test Summary:
============================================================
✅ [PASS]: Reused Session
✅ [PASS]: Hourly Data Conversion
✅ [PASS]: Cumulative Sum Across Days
============================================================
```

## Security Notes

**IMPORTANT:** Never commit credentials to git!

- The test script accepts credentials via environment variables or arguments
- Never hardcode credentials in the script
- `.gitignore` is configured to exclude credential files
- Use environment variables for automated testing

## Troubleshooting

### "No CSRF token found!"

This indicates a problem with the ACWD portal login page structure. The integration may need to be updated.

### "Login failed"

- Verify your credentials are correct
- Check if you can log in to <https://portal.acwd.org/portal/> manually
- Ensure your account is active

### Connection timeouts

- Check your internet connection
- The ACWD portal might be down or experiencing issues
- Try again later

---

## Unit Tests (pytest)

The integration uses [pytest-homeassistant](https://pypi.org/project/pytest-homeassistant/) for testing against real Home Assistant types and fixtures. **559 tests** with **100% line and branch coverage**.

### Running Unit Tests

**Install test dependencies:**

```bash
pip install -r requirements-test.txt
```

**Run all tests:**

```bash
pytest
```

All configuration (coverage, markers, test paths) is in `pyproject.toml` — no extra flags needed.

**Run specific test file:**

```bash
pytest tests/test_acwd_api.py -v
```

### Test Suite Overview

| File | Tests | Covers |
|------|------:|--------|
| `test_init.py` | 114 | Coordinator, services, setup/unload, auto-import logic |
| `test_acwd_api_mfa.py` | 63 | One-time-code challenge in login responses |
| `test_acwd_api.py` | 56 | Login paths, get_usage_data, logout, meter discovery |
| `test_sensor.py` | 47 | Sensor entities, billing cycle data, device info |
| `test_acwd_api_payloads.py` | 44 | Exact request bodies, headers and URLs sent to the portal |
| `test_config_flow_mfa.py` | 44 | Setup flow, including the verification code steps |
| `test_helpers.py` | 43 | Date/time parsing, API response parsing, timezone helpers |
| `test_statistics.py` | 28 | Hourly statistics import, baseline calculations |
| `test_statistics_extended.py` | 28 | Quarter-hourly, daily statistics, edge cases |
| `test_http_reliability.py` | 23 | HTTP timeouts, network error handling, CSRF resilience |
| `test_keepalive.py` | 18 | Session keepalive between polls |
| `test_options_flow.py` | 12 | Options flow for the water rate |
| `test_cost.py` | 11 | Hourly cost statistic |
| `test_log_redaction.py` | 11 | Contact values and login payloads kept out of logs |
| `test_config_flow.py` | 10 | Config UI flow, validation, error handling |
| `test_statistics_recorder.py` | 7 | Re-imports against a real recorder |

### Custom Markers

```bash
pytest -m unit         # Unit tests (no network, no HA core)
pytest -m integration  # Integration tests requiring HA fixtures
pytest -m slow         # Tests that take significant time
pytest -m timezone     # Timezone-sensitive logic tests
```

### Continuous Integration

Tests run automatically on GitHub Actions for every push and pull request:

- **Python Version**: 3.14 (required by pytest-homeassistant)
- **Platform**: Ubuntu latest
- **Coverage Reporting**: Codecov and SonarQube

View test results at: https://github.com/funkadelic/ha-acwd/actions
