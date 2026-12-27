# Changelog

All notable changes to this project will be documented in this file.

The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.0.0/),
and this project adheres to [Semantic Versioning](https://semver.org/spec/v2.0.0.html).

## [1.5.2](https://github.com/funkadelic/ha-acwd/compare/v1.5.1...v1.5.2) (2026-12-27)


### Changed

* bump actions/create-github-app-token from 3.4.0 to 3.5.0 ([#186](https://github.com/funkadelic/ha-acwd/issues/186)) ([0a02cb0](https://github.com/funkadelic/ha-acwd/commit/0a02cb08a4fc962d925d521821608bea1f62938e))
* bump googleapis/release-please-action ([#185](https://github.com/funkadelic/ha-acwd/issues/185)) ([35da051](https://github.com/funkadelic/ha-acwd/commit/35da05193454066c982541d8eaf6a3028e2b2750))
* bump pytest-homeassistant ([#188](https://github.com/funkadelic/ha-acwd/issues/188)) ([5112bce](https://github.com/funkadelic/ha-acwd/commit/5112bce34f02aabdd9f138d082068f7c3c3bb36a))
* bump SonarSource/sonarqube-scan-action from 8.5.1 to 9.0.0 ([#187](https://github.com/funkadelic/ha-acwd/issues/187)) ([442d83e](https://github.com/funkadelic/ha-acwd/commit/442d83ecd2312577df39e3ab7d345a86432381db))

## [1.5.1](https://github.com/funkadelic/ha-acwd/compare/v1.5.0...v1.5.1) (2026-12-22)


### Fixed

* check the portal session more often to avoid idle sign-outs ([#181](https://github.com/funkadelic/ha-acwd/issues/181)) ([98e6351](https://github.com/funkadelic/ha-acwd/commit/98e6351bca81578f159258dd75020ab04161237c))


### Changed

* group Dependabot patch updates separately ([#174](https://github.com/funkadelic/ha-acwd/issues/174)) ([d82295d](https://github.com/funkadelic/ha-acwd/commit/d82295db75ee58b7c1f210da4eccb750a8c4c22c))
* pin all GitHub Actions to commit SHAs ([#180](https://github.com/funkadelic/ha-acwd/issues/180)) ([b0a3eb9](https://github.com/funkadelic/ha-acwd/commit/b0a3eb94048e09bf0060ddc24eddf513f47021be))
* run the Sonar scan in its own job without a stored token ([#178](https://github.com/funkadelic/ha-acwd/issues/178)) ([e4bef0d](https://github.com/funkadelic/ha-acwd/commit/e4bef0dda453f9df9bfbb7627f1f4c645a2e5138))
* update mutmut requirement from &lt;4,&gt;=3.9.0 to &gt;=3.10.0,&lt;4 ([#173](https://github.com/funkadelic/ha-acwd/issues/173)) ([d3ce51b](https://github.com/funkadelic/ha-acwd/commit/d3ce51bcf430722ccab36a128529c43a2055e437))


### Documentation

* add a security policy ([#176](https://github.com/funkadelic/ha-acwd/issues/176)) ([f74b4c2](https://github.com/funkadelic/ha-acwd/commit/f74b4c23fcef4666f54f7dd5cef0a1b5e0969557))
* note that development needs Python 3.14.2 or newer ([#183](https://github.com/funkadelic/ha-acwd/issues/183)) ([cc0175a](https://github.com/funkadelic/ha-acwd/commit/cc0175ac398a851f72eba4f7d0633a9d69b574f1))


### Testing

* cap habluetooth below 10 ([#179](https://github.com/funkadelic/ha-acwd/issues/179)) ([b8445e2](https://github.com/funkadelic/ha-acwd/commit/b8445e2dc362b57154a038284152ba9084bc384b))
* switch to the pytest-homeassistant harness ([#182](https://github.com/funkadelic/ha-acwd/issues/182)) ([34e7f1d](https://github.com/funkadelic/ha-acwd/commit/34e7f1dd329fac62a1abde829a99b7f63b9fa563))

## [1.5.0](https://github.com/funkadelic/ha-acwd/compare/v1.4.0...v1.5.0) (2026-12-10)


### What's new

* When ACWD asks you to sign in again, the verification code now goes straight to the text or email you picked last time, so re-authentication skips a step. If sending there fails, the integration asks you to choose again. To switch, open **Configure** on the integration. The integration still asks once, the first time you re-authenticate after upgrading.
* INSTALLATION.md now has steps for removing the integration, including when you have more than one ACWD account.


### Added

* remember the verification code channel when signing in again ([#172](https://github.com/funkadelic/ha-acwd/issues/172)) ([390cbc5](https://github.com/funkadelic/ha-acwd/commit/390cbc5dbe78f0da61f4edc6fd8e1f5c45c1516a))


### Fixed

* keep the session's last confirmed time across restarts ([#170](https://github.com/funkadelic/ha-acwd/issues/170)) ([6f270bb](https://github.com/funkadelic/ha-acwd/commit/6f270bb83eec0b0ed0d7072d9d30a1c0bd12ae3f))


### Changed

* move the coordinator and base entity into their own modules and keep them on the config entry ([#161](https://github.com/funkadelic/ha-acwd/issues/161)) ([ade9eb9](https://github.com/funkadelic/ha-acwd/commit/ade9eb96c400f2654d0fc79c6f23ec15f31bdeeb))
* pre-commit autoupdate ([#169](https://github.com/funkadelic/ha-acwd/issues/169)) ([860cbaf](https://github.com/funkadelic/ha-acwd/commit/860cbaf1d5cbef7fb7b098eabdd5479672c4346f))

## [1.4.0](https://github.com/funkadelic/ha-acwd/compare/v1.3.1...v1.4.0) (2026-12-06)

### What's new

In our testing since ACWD added verification codes, a sign-in has lasted anywhere from about 3 hours to almost a full day before ACWD asked for a new code: roughly 3, 6, 22 and 23 hours so far. The endings didn't fall at a set time of day or after a set length of time, so for now expect to enter a code about once a day, sometimes more often. We'll keep looking for ways to make those sign-ins last longer on the integration's side. The new logging below is the first step, since it shows exactly when each one ended.

* If ACWD's portal is down or returns an error when you sign in, as opposed to your sign-in expiring, setup and re-authentication now show a connection error instead of asking for your password again.
* If ACWD says your account needs to be migrated, setup now tells you to finish that at portal.acwd.org first.
* When your ACWD sign-in expires, the integration now logs how long it lasted and when it last worked. If you're asked for a new verification code more often than you expect, include those lines when you open an issue. They appear only when the integration's log level is info or lower.


### Added

* log how long the portal session lasted when it expires ([#168](https://github.com/funkadelic/ha-acwd/issues/168)) ([2632169](https://github.com/funkadelic/ha-acwd/commit/26321695fed8b03edb13c11ad49c903619da8187))


### Fixed

* stop asking for the password when the ACWD portal is down ([#164](https://github.com/funkadelic/ha-acwd/issues/164)) ([e0af89c](https://github.com/funkadelic/ha-acwd/commit/e0af89c23f6b8cbd78c69f9de2e71bb4e8ccd729))


### Changed

* update mutmut requirement from &lt;4,&gt;=3.8.1 to &gt;=3.9.0,&lt;4 ([#167](https://github.com/funkadelic/ha-acwd/issues/167)) ([8fdc0a8](https://github.com/funkadelic/ha-acwd/commit/8fdc0a8665d346b402943783b4638bd92c6dcc16))


### Testing

* wait for reauth reloads before the setup patch is removed ([#166](https://github.com/funkadelic/ha-acwd/issues/166)) ([25b0505](https://github.com/funkadelic/ha-acwd/commit/25b0505a97f23e0afe1428c6acf6220d2153afe3))

## [1.3.1](https://github.com/funkadelic/ha-acwd/compare/v1.3.0...v1.3.1) (2026-12-04)


### What's new

* Re-importing a day now moves the running totals of the days after it, so the Energy dashboard no longer shows a large negative or positive bar at the next midnight. You can fill in the gaps since December 1 in any order, even after the later days are already in.
* If yesterday's import fails right after Home Assistant starts, the integration tries again on the next hourly update. Before, that day's last hours could stay missing.

#### From 1.3.0

_1.3.0 shipped a few hours earlier. If you're upgrading from 1.2.x, these notes apply too._

As of December 1, 2026, ACWD's portal asks for a one-time verification code when you sign in, sent to your phone or email. This release is a first pass at handling it. Home Assistant starts a reauthentication flow and prompts you for the code, and the integration then tries to keep that sign-in active so you aren't asked again on every update. ACWD's own phone app also appears to sign you out after a while and ask for a new code, even with Face ID turned on, so for now expect to enter a code now and then (Home Assistant shows a card in Settings → Repairs when your sign-in expires). Quick follow-up releases may adjust how the integration keeps you signed in, with the goal of holding that session open indefinitely.

If your Energy dashboard has water usage gaps since December 1, run the `acwd.import_hourly_data` action once for each missing day. The steps are in [Manual Data Import Services](https://github.com/funkadelic/ha-acwd/blob/main/INSTALLATION.md#manual-data-import-services).

* Works with ACWD's new verification code sign-in. Enter the code ACWD sends by text or email when you add the integration, and again from Settings → Repairs when Home Assistant asks you to sign in again. Troubleshooting in INSTALLATION.md has the steps.
* The integration keeps its ACWD session open between updates, so you only need a new code when that session ends, for example after Home Assistant has been off for a while.
* If ACWD rejects the saved password, for example after you change it, Home Assistant now asks for the new one instead of retrying every hour.
* Importing an older day no longer breaks the running total in the Energy dashboard.


### Fixed

* keep later running totals in step when a past day is re-imported ([#162](https://github.com/funkadelic/ha-acwd/issues/162)) ([01eb83a](https://github.com/funkadelic/ha-acwd/commit/01eb83adca4566832c35c623e7cd9021835594b3))

## [1.3.0](https://github.com/funkadelic/ha-acwd/compare/v1.2.0...v1.3.0) (2026-12-03)


### What's new

As of December 1, 2026, ACWD's portal asks for a one-time verification code when you sign in, sent to your phone or email. This release is a first pass at handling it. Home Assistant starts a reauthentication flow and prompts you for the code, and the integration then tries to keep that sign-in active so you aren't asked again on every update. ACWD's own phone app also appears to sign you out after a while and ask for a new code, even with Face ID turned on, so for now expect to enter a code now and then (Home Assistant shows a card in Settings → Repairs when your sign-in expires). Quick follow-up releases may adjust how the integration keeps you signed in, with the goal of holding that session open indefinitely.

If your Energy dashboard has water usage gaps since December 1, run the `acwd.import_hourly_data` action once for each missing day. The steps are in [Manual Data Import Services](https://github.com/funkadelic/ha-acwd/blob/main/INSTALLATION.md#manual-data-import-services).

* Works with ACWD's new verification code sign-in. Enter the code ACWD sends by text or email when you add the integration, and again from Settings → Repairs when Home Assistant asks you to sign in again. Troubleshooting in INSTALLATION.md has the steps.
* The integration keeps its ACWD session open between updates, so you only need a new code when that session ends, for example after Home Assistant has been off for a while.
* If ACWD rejects the saved password, for example after you change it, Home Assistant now asks for the new one instead of retrying every hour.
* Importing an older day no longer breaks the running total in the Energy dashboard.


### Added

* enter the verification code during setup and when signing in again ([#154](https://github.com/funkadelic/ha-acwd/issues/154)) ([fe0b959](https://github.com/funkadelic/ha-acwd/commit/fe0b9597ab982d2242a47c0d7eaa37f777d10530))
* support portal logins that ask for a verification code ([#151](https://github.com/funkadelic/ha-acwd/issues/151)) ([d4376f6](https://github.com/funkadelic/ha-acwd/commit/d4376f6b8de3c8dbf19d0ec5a107d116925a9ee2))


### Fixed

* ask for the new password when ACWD rejects the saved one ([#158](https://github.com/funkadelic/ha-acwd/issues/158)) ([f2fc9d0](https://github.com/funkadelic/ha-acwd/commit/f2fc9d0470d825595c8d81aa05f8a167aec0773e))
* continue the running total when importing an older day ([#155](https://github.com/funkadelic/ha-acwd/issues/155)) ([a944b0f](https://github.com/funkadelic/ha-acwd/commit/a944b0fb0e6458f2ac7adad39c7719a69a64bdb0))
* keep the portal session alive between hourly polls ([#156](https://github.com/funkadelic/ha-acwd/issues/156)) ([421b5e9](https://github.com/funkadelic/ha-acwd/commit/421b5e9041fbecaf306fc2bf01a5204824d52860))
* retry a failed session keepalive soon and stop probing an expired session ([#160](https://github.com/funkadelic/ha-acwd/issues/160)) ([da6c240](https://github.com/funkadelic/ha-acwd/commit/da6c240ab16206e500d15ab5bb0905e5453b191a))
* stop portal requests when the page has no fresh CSRF token ([#153](https://github.com/funkadelic/ha-acwd/issues/153)) ([5dcdf5a](https://github.com/funkadelic/ha-acwd/commit/5dcdf5ac490c17f08d66d5968a236885fc833951))
* treat empty usage values from the portal as unknown instead of failing ([#152](https://github.com/funkadelic/ha-acwd/issues/152)) ([17e4c8d](https://github.com/funkadelic/ha-acwd/commit/17e4c8d06d10b127c8a2d01adaaf371536b47f5d))


### Changed

* auto-merge Dependabot PRs with the App token so release-please runs ([#146](https://github.com/funkadelic/ha-acwd/issues/146)) ([09e864a](https://github.com/funkadelic/ha-acwd/commit/09e864adba98c909619bd50cb4bef430ec5c271a))
* bump home-assistant/actions/hassfest ([#143](https://github.com/funkadelic/ha-acwd/issues/143)) ([9a686ec](https://github.com/funkadelic/ha-acwd/commit/9a686ecee8f9e94cd500aada21f047cd8a7e10c5))
* bump home-assistant/actions/hassfest ([#147](https://github.com/funkadelic/ha-acwd/issues/147)) ([0241b2b](https://github.com/funkadelic/ha-acwd/commit/0241b2b1478594d41f739acb9b84b33d049b7664))
* bump user agent to chrome 158 ([#149](https://github.com/funkadelic/ha-acwd/issues/149)) ([f32ed9e](https://github.com/funkadelic/ha-acwd/commit/f32ed9e9df8fc726d1fa0c6580221fdeb6dd0d8e))
* pre-commit autoupdate ([#144](https://github.com/funkadelic/ha-acwd/issues/144)) ([549432d](https://github.com/funkadelic/ha-acwd/commit/549432d8f57c354dcc1c40f2ce97ecab6e8db1c2))
* run the labeler on pull_request now that pull_request_target is restricted ([#159](https://github.com/funkadelic/ha-acwd/issues/159)) ([09851ae](https://github.com/funkadelic/ha-acwd/commit/09851ae24201a6b598aa3a19c9017e9a9937ea51))
* update mutmut requirement from &lt;4,&gt;=3.8.0 to &gt;=3.8.1,&lt;4 ([#145](https://github.com/funkadelic/ha-acwd/issues/145)) ([f508831](https://github.com/funkadelic/ha-acwd/commit/f508831de83a6d3438469e567340278bb782b3ea))
* update pytest-homeassistant-custom-component requirement ([#139](https://github.com/funkadelic/ha-acwd/issues/139)) ([4d67c87](https://github.com/funkadelic/ha-acwd/commit/4d67c87f97d50d18de4b0cabb0469ea855541c32))
* update pytest-homeassistant-custom-component requirement ([#142](https://github.com/funkadelic/ha-acwd/issues/142)) ([ca3311e](https://github.com/funkadelic/ha-acwd/commit/ca3311ec29eae4cc01117c242b165f7b6883c95f))
* update pytest-mock requirement from &gt;=3.16.0 to &gt;=3.17.0 ([#140](https://github.com/funkadelic/ha-acwd/issues/140)) ([98250f5](https://github.com/funkadelic/ha-acwd/commit/98250f5cdedcba4e16d0d908fda11046a0b5124c))


### Documentation

* cover the Marketplace in the install steps ([#148](https://github.com/funkadelic/ha-acwd/issues/148)) ([86c8645](https://github.com/funkadelic/ha-acwd/commit/86c8645995bfcf6f3ef30952e0de45570b2c8dd8))
* cover the verification code at setup and when signing in again ([#157](https://github.com/funkadelic/ha-acwd/issues/157)) ([d20e0f5](https://github.com/funkadelic/ha-acwd/commit/d20e0f5a44b452f039f33f72617a0a953b982bae))

## [1.2.0](https://github.com/funkadelic/ha-acwd/compare/v1.1.1...v1.2.0) (2026-10-23)


### What's new

* The ACWD icon and logo now ship with the integration, so Home Assistant 2026.3 and newer loads them locally instead of fetching them from the Home Assistant brands repository. Thanks to @frenck for the contribution.


### Added

* add local brand assets for home assistant 2026.3 and newer ([#137](https://github.com/funkadelic/ha-acwd/issues/137)) ([3ccd9a6](https://github.com/funkadelic/ha-acwd/commit/3ccd9a6cf590f22e027e01a58faf20708e0b7961))


### Changed

* bump home-assistant/actions/hassfest ([#136](https://github.com/funkadelic/ha-acwd/issues/136)) ([1da08ce](https://github.com/funkadelic/ha-acwd/commit/1da08ce6a09a8143d5760785f5249d98c337a80e))
* update pytest-homeassistant-custom-component requirement ([#135](https://github.com/funkadelic/ha-acwd/issues/135)) ([288c5aa](https://github.com/funkadelic/ha-acwd/commit/288c5aada2650481410761ef5c1cf1c4e5983fd5))

## [1.1.1](https://github.com/funkadelic/ha-acwd/compare/v1.1.0...v1.1.1) (2026-10-16)

### What's new

* Three billing cycle sensors have new names: Current Billing Cycle Usage, Current Billing Cycle Projected and Last Billing Cycle Usage (previously Current Cycle Usage, Current Cycle Projected and Last Billing Cycle). Their entity IDs stay the same, so dashboards and automations keep working.
* Fixed sensors switching to a new entity ID starting with `sensor.acwd_water_acwd_water_` after upgrading. Sensors now keep the entity ID your templates and automations already use.


### Fixed

* keep the original entity ids when migrating off the unknown account id ([#132](https://github.com/funkadelic/ha-acwd/issues/132)) ([66ea072](https://github.com/funkadelic/ha-acwd/commit/66ea072b8bf91000a5b55aafb0b9a8363f7b1aee))
* rename the billing cycle sensors and update the docs ([#133](https://github.com/funkadelic/ha-acwd/issues/133)) ([30fb604](https://github.com/funkadelic/ha-acwd/commit/30fb6045c83e8c71980d97cf833cb543d474c290))

## [1.1.0](https://github.com/funkadelic/ha-acwd/compare/v1.0.37...v1.1.0) (2026-10-16)

### Breaking changes

* Requires Home Assistant 2026.3 or newer. Since v1.0.34 the integration has not loaded on earlier versions, and HACS now blocks installing it on them.

### What's new

* Water cost in the Energy dashboard. A new hourly cost statistic prices your usage at ACWD's per-unit rate ($5.38 by default). To use it, go to Settings → Dashboards → Energy, edit your ACWD water source, choose "Use an entity tracking the total costs" and select "ACWD Water Hourly Cost". To change the rate, go to Settings → Devices & Services → ACWD Water Usage → Configure. The meter service charge is not included.
* Fixed water usage restarting at zero at midnight after installing or updating in the afternoon.


### Added

* add an hourly water cost statistic for the energy dashboard ([#129](https://github.com/funkadelic/ha-acwd/issues/129)) ([6e7ec36](https://github.com/funkadelic/ha-acwd/commit/6e7ec36f84f36137c877118a25ff869792be1e73))


### Changed

* add a workflow to publish pre-release builds ([#130](https://github.com/funkadelic/ha-acwd/issues/130)) ([550c1e3](https://github.com/funkadelic/ha-acwd/commit/550c1e32998f9cbdf011ef9c1f073733c084080a))

## [1.0.37](https://github.com/funkadelic/ha-acwd/compare/v1.0.36...v1.0.37) (2026-10-15)

### What's new

* ACWD sensors now show your account name, for example "ACWD - JANE DOE Current Cycle Usage" instead of "ACWD Water - ACWD Water Current Cycle Usage". Entity IDs and history stay the same, and the integration removes the unavailable copies of these sensors that older versions left behind.
* The "Import hourly water usage data" and "Import daily water usage data" actions stay available after you reload the integration. Before, they disappeared until Home Assistant restarted.


### Fixed

* give sensors the real account number instead of unknown ([#123](https://github.com/funkadelic/ha-acwd/issues/123)) ([10c4f4a](https://github.com/funkadelic/ha-acwd/commit/10c4f4a06cbd49c86f9982fadab1fdf8d5972580))
* keep services registered when the integration reloads ([#124](https://github.com/funkadelic/ha-acwd/issues/124)) ([68973ca](https://github.com/funkadelic/ha-acwd/commit/68973ca105e660512531f66e949d2b8a4e76fd74))
* lower beautifulsoup4 floor to match home assistant's pin ([#120](https://github.com/funkadelic/ha-acwd/issues/120)) ([0daff9a](https://github.com/funkadelic/ha-acwd/commit/0daff9addd0cccb8411aedf30d2587e9ca5a6e06))


### Changed

* bump home-assistant/actions/hassfest ([#118](https://github.com/funkadelic/ha-acwd/issues/118)) ([3c998f9](https://github.com/funkadelic/ha-acwd/commit/3c998f9130e41d8e78ca47d324c05c051967a4ae))
* drop the lint workflow that duplicates pre-commit.ci ([#127](https://github.com/funkadelic/ha-acwd/issues/127)) ([c802571](https://github.com/funkadelic/ha-acwd/commit/c8025714dd31cbe760be95e36de0623a62ed9dfe))
* group dependabot updates and add a release cooldown ([#113](https://github.com/funkadelic/ha-acwd/issues/113)) ([63a3852](https://github.com/funkadelic/ha-acwd/commit/63a3852e1e2a14e14e8b74d4a970a2fc42246405))
* pass the app token's client-id instead of the deprecated app-id ([#115](https://github.com/funkadelic/ha-acwd/issues/115)) ([7ebf5da](https://github.com/funkadelic/ha-acwd/commit/7ebf5daec3d3958be7c1c31b3f0f873ff9fb8740))
* pre-commit autoupdate ([#121](https://github.com/funkadelic/ha-acwd/issues/121)) ([25134d5](https://github.com/funkadelic/ha-acwd/commit/25134d578f5f449af1e51c3a091a36910362153c))
* run hassfest and hacs validation on push to main only ([#126](https://github.com/funkadelic/ha-acwd/issues/126)) ([46df243](https://github.com/funkadelic/ha-acwd/commit/46df24331d289463433f9398c0b8445d07964630))
* update api ([#128](https://github.com/funkadelic/ha-acwd/issues/128)) ([5eb0d21](https://github.com/funkadelic/ha-acwd/commit/5eb0d218a78ff22a7017a410b716fd7a4b175dd3))
* update mutmut requirement from &lt;4,&gt;=3.7 to &gt;=3.8.0,&lt;4 ([#111](https://github.com/funkadelic/ha-acwd/issues/111)) ([5683ad3](https://github.com/funkadelic/ha-acwd/commit/5683ad35eaa70834cb28727115988292ff83b909))
* update pytest-homeassistant-custom-component requirement ([#112](https://github.com/funkadelic/ha-acwd/issues/112)) ([0043925](https://github.com/funkadelic/ha-acwd/commit/0043925ce3ce3388492a40f53ec831dcf96390fc))
* update pytest-homeassistant-custom-component requirement ([#116](https://github.com/funkadelic/ha-acwd/issues/116)) ([9c6746a](https://github.com/funkadelic/ha-acwd/commit/9c6746a92366ad93824e9d3b0c6d206ef98465c3))
* update pytest-homeassistant-custom-component requirement ([#119](https://github.com/funkadelic/ha-acwd/issues/119)) ([2c844cb](https://github.com/funkadelic/ha-acwd/commit/2c844cbb5e17b08e1ef5bb60e8c637b20c72cf19))
* update pytest-homeassistant-custom-component requirement ([#122](https://github.com/funkadelic/ha-acwd/issues/122)) ([3fd6b31](https://github.com/funkadelic/ha-acwd/commit/3fd6b31a0620a768da42d91ae58e63e184a78f73))
* update pytest-mock requirement from &gt;=3.15.1 to &gt;=3.16.0 ([#117](https://github.com/funkadelic/ha-acwd/issues/117)) ([8be8c7c](https://github.com/funkadelic/ha-acwd/commit/8be8c7cb7c616015678b010ed294e135a0e3ad3d))


### Testing

* use home assistant's clock for the today-date service check ([#125](https://github.com/funkadelic/ha-acwd/issues/125)) ([a396fc6](https://github.com/funkadelic/ha-acwd/commit/a396fc6545c5629c8136cee547ed9d93663cc486))

## [1.0.36](https://github.com/funkadelic/ha-acwd/compare/v1.0.35...v1.0.36) (2026-09-14)

### What's new

This release contains backend and stability updates only. Nothing changes in how the integration looks or works in Home Assistant.


### Changed

* add mutmut config ([#108](https://github.com/funkadelic/ha-acwd/issues/108)) ([187bbc3](https://github.com/funkadelic/ha-acwd/commit/187bbc35abe80f8872bd4c90ddc2d0b66c7ba62d))
* bump actions/labeler from 6 to 7 ([#93](https://github.com/funkadelic/ha-acwd/issues/93)) ([cb76a4e](https://github.com/funkadelic/ha-acwd/commit/cb76a4ed396b2c111932fdcfc3968f48db3dd4c3))
* bump actions/setup-python from 6 to 7 ([#92](https://github.com/funkadelic/ha-acwd/issues/92)) ([b54c502](https://github.com/funkadelic/ha-acwd/commit/b54c502fabc0b44ab53be3ec1a65fe39ac1e726e))
* bump home-assistant/actions/hassfest ([#105](https://github.com/funkadelic/ha-acwd/issues/105)) ([1efe988](https://github.com/funkadelic/ha-acwd/commit/1efe988e85c75f70e34dda04134f6602717cfc43))
* bump home-assistant/actions/hassfest ([#91](https://github.com/funkadelic/ha-acwd/issues/91)) ([26d12fb](https://github.com/funkadelic/ha-acwd/commit/26d12fbe667d38e3498b34edd63476a508b6db1f))
* bump home-assistant/actions/hassfest ([#96](https://github.com/funkadelic/ha-acwd/issues/96)) ([64ac142](https://github.com/funkadelic/ha-acwd/commit/64ac142e96ceb41d42036f470fa31aae823a661a))
* bump home-assistant/actions/hassfest ([#99](https://github.com/funkadelic/ha-acwd/issues/99)) ([2d5c5ab](https://github.com/funkadelic/ha-acwd/commit/2d5c5ab0317081177e09ed158505c92d7113a43c))
* bump user agent to chrome 153 ([#107](https://github.com/funkadelic/ha-acwd/issues/107)) ([1784570](https://github.com/funkadelic/ha-acwd/commit/1784570a733df622774db3cf6375b430b49f21a5))
* pre-commit autoupdate ([#104](https://github.com/funkadelic/ha-acwd/issues/104)) ([e21054d](https://github.com/funkadelic/ha-acwd/commit/e21054d642d8de49ac62ee13fcbd9f489d8d9525))
* pre-commit autoupdate ([#97](https://github.com/funkadelic/ha-acwd/issues/97)) ([2ceb7e5](https://github.com/funkadelic/ha-acwd/commit/2ceb7e57ea27c5dedfdb59cf5174d498728d84da))
* update pytest-homeassistant-custom-component requirement ([#100](https://github.com/funkadelic/ha-acwd/issues/100)) ([2ab58b9](https://github.com/funkadelic/ha-acwd/commit/2ab58b950dfaab0af8ad8779cba21be67e7ab92e))
* update pytest-homeassistant-custom-component requirement ([#101](https://github.com/funkadelic/ha-acwd/issues/101)) ([601f549](https://github.com/funkadelic/ha-acwd/commit/601f54941b1541db630a5b9220d600b9db300130))
* update pytest-homeassistant-custom-component requirement ([#102](https://github.com/funkadelic/ha-acwd/issues/102)) ([e60bf0f](https://github.com/funkadelic/ha-acwd/commit/e60bf0f9760586ab73519eb39e51646104cda161))
* update pytest-homeassistant-custom-component requirement ([#103](https://github.com/funkadelic/ha-acwd/issues/103)) ([3465c94](https://github.com/funkadelic/ha-acwd/commit/3465c945c2c63cda31f6d021cce2289d1be6f68f))
* update pytest-homeassistant-custom-component requirement ([#106](https://github.com/funkadelic/ha-acwd/issues/106)) ([6e1810d](https://github.com/funkadelic/ha-acwd/commit/6e1810d91575a56809a8d55b9fb53a76dfc00d34))
* update pytest-homeassistant-custom-component requirement ([#94](https://github.com/funkadelic/ha-acwd/issues/94)) ([3bbd53f](https://github.com/funkadelic/ha-acwd/commit/3bbd53f7ce347b8825a3caf06217ae6fde9f05ce))
* update pytest-homeassistant-custom-component requirement ([#98](https://github.com/funkadelic/ha-acwd/issues/98)) ([1a8f3ad](https://github.com/funkadelic/ha-acwd/commit/1a8f3adcf4ba5bfb32f716f0278a5830180eda6c))


### Documentation

* tighten readme, installation and contributing guides ([#110](https://github.com/funkadelic/ha-acwd/issues/110)) ([6653b0d](https://github.com/funkadelic/ha-acwd/commit/6653b0d695b864a0007aa1b77a69df754a7e0405))


### Testing

* tighten assertions flagged by mutation testing ([#109](https://github.com/funkadelic/ha-acwd/issues/109)) ([397e521](https://github.com/funkadelic/ha-acwd/commit/397e5216972b80883e4879e6c65d844dbf341c3d))

## [1.0.35](https://github.com/funkadelic/ha-acwd/compare/v1.0.34...v1.0.35) (2026-07-25)


### Changed

* add pre-commit.ci config for autofix and monthly autoupdate ([#90](https://github.com/funkadelic/ha-acwd/issues/90)) ([e17455c](https://github.com/funkadelic/ha-acwd/commit/e17455c639ec1b2e127504680ee0aadedad202e5))
* bump home-assistant/actions/hassfest ([#84](https://github.com/funkadelic/ha-acwd/issues/84)) ([15ec490](https://github.com/funkadelic/ha-acwd/commit/15ec4905430c32effc67f74d7f0b2efeafa30442))
* update pytest-homeassistant-custom-component requirement ([#85](https://github.com/funkadelic/ha-acwd/issues/85)) ([6e342ee](https://github.com/funkadelic/ha-acwd/commit/6e342ee2c5e21e26aa5c807259a29d62b04736c0))
* update pytest-homeassistant-custom-component requirement ([#86](https://github.com/funkadelic/ha-acwd/issues/86)) ([ff4c3ef](https://github.com/funkadelic/ha-acwd/commit/ff4c3ef6375e359295cc87a0b9b24296c4571ef2))
* update pytest-homeassistant-custom-component requirement ([#88](https://github.com/funkadelic/ha-acwd/issues/88)) ([4c95ade](https://github.com/funkadelic/ha-acwd/commit/4c95ade6bcad2afa28823ca62fc0a24b8c8f5ac2))

## [1.0.34](https://github.com/funkadelic/ha-acwd/compare/v1.0.33...v1.0.34) (2026-06-23)


### Changed

* add workflow_dispatch trigger to release-please ([#80](https://github.com/funkadelic/ha-acwd/issues/80)) ([4d21b03](https://github.com/funkadelic/ha-acwd/commit/4d21b03f2d3052605d39a56eec4660aa1072fe58))
* bump actions/checkout from 6 to 7 ([#78](https://github.com/funkadelic/ha-acwd/issues/78)) ([4092c1d](https://github.com/funkadelic/ha-acwd/commit/4092c1d39f6c631d397132002849794c0e9ef4bd))
* bump codecov/codecov-action from 6 to 7 ([#71](https://github.com/funkadelic/ha-acwd/issues/71)) ([4d1c8d1](https://github.com/funkadelic/ha-acwd/commit/4d1c8d1076075c47095aa537a77551a09985525c))
* bump googleapis/release-please-action from 4 to 5 ([#63](https://github.com/funkadelic/ha-acwd/issues/63)) ([341cbfc](https://github.com/funkadelic/ha-acwd/commit/341cbfc223f21fc28abd8a7c867495fa14f1a4c4))
* bump hacs/action ([#75](https://github.com/funkadelic/ha-acwd/issues/75)) ([8be0cac](https://github.com/funkadelic/ha-acwd/commit/8be0cac6f0b77dfbffabfa88b305fcb9f28d0392))
* bump home-assistant/actions ([#69](https://github.com/funkadelic/ha-acwd/issues/69)) ([9f69786](https://github.com/funkadelic/ha-acwd/commit/9f69786f9b15cdaed8832e875eeda2c9fc129fcc))
* bump home-assistant/actions ([#74](https://github.com/funkadelic/ha-acwd/issues/74)) ([c432773](https://github.com/funkadelic/ha-acwd/commit/c432773ac42987c564e89cc33244aec537e78a00))
* bump SonarSource/sonarqube-scan-action from 7 to 8 ([#67](https://github.com/funkadelic/ha-acwd/issues/67)) ([8ea3e0c](https://github.com/funkadelic/ha-acwd/commit/8ea3e0c0ae54efcdb6c7fdef58b4691e7100db13))
* bump user-agent and test dependency ([#73](https://github.com/funkadelic/ha-acwd/issues/73)) ([372978e](https://github.com/funkadelic/ha-acwd/commit/372978e8f3fe009be74f80d7f7739e968e241e86))
* show build/ci/chore commits in release notes ([#82](https://github.com/funkadelic/ha-acwd/issues/82)) ([0f523a4](https://github.com/funkadelic/ha-acwd/commit/0f523a4dd165272f71ff2307f08838770166a56e))
* update beautifulsoup4 requirement from &gt;=4.14.3 to &gt;=4.15.0 ([#77](https://github.com/funkadelic/ha-acwd/issues/77)) ([53736eb](https://github.com/funkadelic/ha-acwd/commit/53736ebe15771d6995320dcd0420033c505e4a51))
* update freezegun requirement from &gt;=1.2.0 to &gt;=1.5.5 ([#66](https://github.com/funkadelic/ha-acwd/issues/66)) ([d11dc3d](https://github.com/funkadelic/ha-acwd/commit/d11dc3d3c8c2df30645ece3a1575838fb1e1dea0))
* update pytest-homeassistant-custom-component requirement ([#65](https://github.com/funkadelic/ha-acwd/issues/65)) ([03df4d8](https://github.com/funkadelic/ha-acwd/commit/03df4d8ec41297e66ec1c8f45f811395c58cae2a))
* update pytest-homeassistant-custom-component requirement ([#72](https://github.com/funkadelic/ha-acwd/issues/72)) ([dcc9822](https://github.com/funkadelic/ha-acwd/commit/dcc9822883544e106c2a9b5b96140e168b123460))
* update pytest-homeassistant-custom-component requirement ([#76](https://github.com/funkadelic/ha-acwd/issues/76)) ([dd73660](https://github.com/funkadelic/ha-acwd/commit/dd7366023467090a1c49ad3cdfa89714902d73c3))
* update pytest-homeassistant-custom-component requirement ([#79](https://github.com/funkadelic/ha-acwd/issues/79)) ([56a25ff](https://github.com/funkadelic/ha-acwd/commit/56a25fffb07f9f60d19853aad05e95f3cc58c0e7))
* update pytest-mock requirement from &gt;=3.10.0 to &gt;=3.15.1 ([#64](https://github.com/funkadelic/ha-acwd/issues/64)) ([2ef16d1](https://github.com/funkadelic/ha-acwd/commit/2ef16d1434fdba4be46552ed86f2673ce13a4c78))
* upgrade to Python 3.14 and adopt PEP 758 except syntax ([#70](https://github.com/funkadelic/ha-acwd/issues/70)) ([296f12f](https://github.com/funkadelic/ha-acwd/commit/296f12fa5073c4c01a2c123bca22cf158df5d55e))

## [1.0.33](https://github.com/funkadelic/ha-acwd/compare/v1.0.32...v1.0.33) (2026-04-24)


### Fixed

* prevent negative midnight water usage from import ordering ([#61](https://github.com/funkadelic/ha-acwd/issues/61)) ([22ef320](https://github.com/funkadelic/ha-acwd/commit/22ef32045c7cd89a7be6f106bd473d2ae4b40bfe))

## [1.0.32](https://github.com/funkadelic/ha-acwd/compare/v1.0.31...v1.0.32) (2026-04-16)


### Fixed

* add zip_release to hacs.json for filename support ([#53](https://github.com/funkadelic/ha-acwd/issues/53)) ([fcc351e](https://github.com/funkadelic/ha-acwd/commit/fcc351e9e259252c1483ad4e5ca6ff6473384c06))

## [Unreleased]

## [1.0.31] - 2026-04-11

### Documentation

- bump minimum Home Assistant version to 2025.4 (#50)
- add .python-version and document pyenv auto-selection (#49)
- add contributing guide with development setup instructions (#48)
## [1.0.30] - 2026-04-04

### Fixed

- use meter_number in daily stats import (#47)
## [1.0.29] - 2026-04-01

### Changed

- migrate tests to pytest-homeassistant-custom-component (#46)
- bump codecov/codecov-action from 5 to 6 (#45)
## [1.0.28] - 2026-03-27

### Fixed

- remove requests from requirements to avoid HA version conflict (#44)
## [1.0.27] - 2026-03-27

### Fixed

- add session teardown and transient network retry to coordinator (#41)

### Changed

- bump beautifulsoup4 and requests dependency minimums (#43)
- convert f-string logging to lazy %s formatting (G004) (#42)
- Revise README (#40)
## [1.0.26] - 2026-03-17

### Changed

- bump test dependency minimum floors and drop zipp pin (#38)
- reduce cognitive complexity of login() in acwd_api.py (#37)
- extract _get_baseline_sum helper to reduce statistics complexity (#36)

### Testing

- achieve 100% code coverage (#39)
## [1.0.25] - 2026-03-10

### Changed

- extract meter discovery into _discover_meter helper (#35)
- narrow exception handling across API client and config flow (#34)
- bump SonarSource/sonarqube-scan-action from 6 to 7 (#32)
- split runtime deps into requirements.txt for Dependabot visibility (#33)
## [1.0.24] - 2026-03-06

### Changed

- Add badges to README for integration visibility (#30)
- Centralize date/time parsing helpers (#28)
- Centralize API response JSON parsing (#27)
- Add unit tests for sensor, config flow, and statistics (#26)

### Testing

- increase __init__.py test coverage from 55% to 98% (#31)
- increase ACWD API and statistics test coverage (#29)
## [1.0.23] - 2026-03-03

### Added

- add HTTP timeout parameters and exception handling to all API calls (#25)
## [1.0.22] - 2026-03-02

### Fixed

- use changelog content as GitHub release notes (#22)

### Changed

- add Codecov coverage and test analytics reporting (#24)
- add dependabot config for Python pip dependencies (#23)
- remove unused imports and use centralized format constants (#19)
- domain-level service lifecycle (Phase 02) (#18)

### Testing

- add unit tests for _get_coordinator and handler error paths (#21)
- add unit tests for helpers.py local_midnight() (#20)
## [1.0.21] - 2026-02-26

### Fixed

- requirements-test.txt to reduce vulnerabilities (#17)

### Changed

- auto-generate changelog from commit messages (#16)
## [1.0.20] - 2026-02-26

## [1.0.19] - 2026-02-03

### Fixed

- Added `mean_type=StatisticMeanType.NONE` to StatisticMetaData for Home Assistant 2026.11 compatibility (fixes deprecation warning)

### Improved

- Added service descriptions for better discoverability in Home Assistant UI

## [1.0.18] - 2025-12-11

### Changed

- Reduced manual import date constraint from 2 days to 1 day to align with ACWD's reporting delay
- Users can now manually re-import yesterday's data to fix incomplete imports (e.g., on Dec 12, can import Dec 11)

## [1.0.17] - 2025-12-11

### Changed

- Extended yesterday's data import window from 12-6 AM to 12 AM-12 PM (noon)
- Provides 12 hourly attempts instead of 6 to catch yesterday's final hours (9-11 PM) due to ACWD's reporting delay which can span 6+ hours
- Reduces likelihood of missing last few hours of yesterday's usage data

## [1.0.16] - 2025-12-10

### Fixed

- Fixed negative water usage values caused by incorrect timezone handling in baseline calculation
- Baseline now properly uses local timezone midnight (e.g., Dec 10 00:00 PST = Dec 10 08:00 UTC) to correctly identify yesterday's final hour

## [1.0.15] - 2025-12-09

### Fixed

- Fixed missing last few hours of yesterday's data by automatically re-importing yesterday's complete data during early morning hours (midnight - 6 AM)
- This addresses the edge case where yesterday's final hours (typically 9 PM - 11 PM) only become available after midnight due to ACWD's 3-4 hour reporting delay

## [1.0.14] - 2025-12-09

### Fixed

- Fixed type comparison error when timestamp is returned as float instead of datetime object

## [1.0.13] - 2025-12-09

### Fixed

- Fixed negative cumulative values at midnight by ensuring baseline starts from previous day's final sum
- Added validation test to verify cumulative sum calculations across day boundaries

## [1.0.12] - 2025-12-09

### Fixed

- Fixed statistics import database error by removing `mean_type=None` parameter (NOT NULL constraint)

## [1.0.11] - 2025-12-08

### Fixed

- Fixed statistics import error
- Fixed initial import error

## [1.0.10] - 2025-12-07

### Added

- One-time initial import of yesterday's data on first setup

### Changed

- Changed automatic import to fetch today's partial data every hour instead of yesterday's complete data once per day

## [1.0.9] - 2025-12-07

### Changed

- **Reduced update interval from 6 hours to 1 hour for more frequent data checks**
- **Changed automatic import to fetch yesterday's data (1 day ago) instead of 2 days ago**
  - Allows for faster data availability in Home Assistant
  - Integration will now attempt to import yesterday's data and log when data becomes available
- **Added logging to show the last hourly window with non-zero usage**
  - Helps identify actual ACWD data reporting delay
  - Logged as: "Last hour with data for YYYY-MM-DD: HH:MM AM/PM"

## [1.0.8] - 2025-12-07

### Removed

- **Removed automatic initial 7-day history import on first setup**
  - Eliminates complexity and prevents duplicate import issues
  - Users can still import historical data using the `acwd.import_usage_data` service
  - Automatic daily import continues to work normally (imports yesterday's data each day)
  - Simplifies codebase and makes integration more reliable

### Fixed

- Added `mean_type=None` to all StatisticMetaData to comply with Home Assistant 2026.11 requirements

## [1.0.7] - 2025-12-07

### Changed

- **Statistics ID now uses meter number instead of internal account number**
  - Provides clearer identification of which meter the statistics belong to
  - **Note**: This creates a new statistic. Old statistics with the previous ID will remain but won't receive new data.

## [1.0.6] - 2025-12-07

### Fixed

- **CRITICAL**: Fixed sensor values being inflated by 748x (showing millions of gallons instead of thousands)
  - Billing API returns values already in gallons, not HCF
  - Removed incorrect HCF-to-gallons conversion from all billing cycle sensors
  - Affected sensors: Current Cycle Usage, Current Cycle Projected, Last Billing Cycle, Average Usage, Highest Usage Ever
  - Example: Sensor now correctly shows ~8,873 gallons instead of 6,637,281 gallons

## [1.0.5] - 2025-12-07

### Fixed

- Added missing `recorder` dependency to manifest.json (required for statistics import functionality)
- Fixed hourly timestamp parsing to correctly parse "12:00 AM" format from API (was showing all hours as 00:00)

### Changed

- Updated repository URLs to correct location (funkadelic/ha-acwd)
- Added hassfest GitHub workflow for automated validation

## [1.0.4] - 2025-12-06

### Fixed

- Fixed statistics import inflating water usage by 748x due to incorrect HCF-to-gallons conversion
- Fixed Energy Dashboard showing misleading billing cycle totals instead of daily consumption

### Changed

- Removed state_class from Current Cycle Usage sensor to prevent it from appearing in Energy Dashboard (use imported hourly statistics instead)
- Statistics import now correctly uses raw gallon values from API without conversion

## [1.0.3] - 2025-12-06

### Fixed

- Fixed hourly usage data not being retrieved from ACWD portal API
- Fixed API request format to match browser behavior (Type='G' for graph mode, lowercase csrftoken header)
- Fixed date format for API requests (changed from MM/DD/YYYY to "Month D, YYYY")
- Implemented automatic AMI (smart) water meter discovery via BindMultiMeter API endpoint
- Added proper meter selection to prioritize AMI-enabled meters with hourly data capability

### Changed

- Updated API client to automatically detect and use AMI water meters for hourly usage data
- Improved CSRF token handling with fresh token fetched from usage page before each request

## [1.0.2] - 2025-12-05

### Added

- Added test_login.py script for local testing with credentials via environment variables, CLI args, or interactive prompt
- Added TESTING.md with comprehensive testing documentation
- Added .github/workflows/release.yml for automated releases

### Fixed

- Fixed statistics import failing due to CSRF token errors by creating fresh client instances for initial import and manual services

### Changed

- Updated .gitignore to exclude credential files

## [1.0.1] - 2025-12-05

### Fixed

- Fixed statistics import failing due to CSRF token errors from repeated login/logout cycles
- Fixed Energy Dashboard showing confusing partial data for current day
- Changed Current Cycle Usage sensor from TOTAL_INCREASING to TOTAL state class

### Changed

- Initial history import now reuses single session instead of login/logout per day
- Manual import services now create fresh client instances

## [1.0.0] - 2025-12-05

### Added

- Initial release
- ACWD Water Usage integration for Home Assistant
- Support for Energy Dashboard with hourly statistics
- Automatic import of last 7 days on first installation
- Manual import services for hourly and daily data
- Five water usage sensors (current cycle, projected, last billing, average, highest)
- 15-minute interval support via manual service

[Unreleased]: https://github.com/funkadelic/ha-acwd/compare/v1.0.31...HEAD
[1.0.31]: https://github.com/funkadelic/ha-acwd/compare/v1.0.30...v1.0.31
[1.0.30]: https://github.com/funkadelic/ha-acwd/compare/v1.0.29...v1.0.30
[1.0.29]: https://github.com/funkadelic/ha-acwd/compare/v1.0.28...v1.0.29
[1.0.28]: https://github.com/funkadelic/ha-acwd/compare/v1.0.27...v1.0.28
[1.0.27]: https://github.com/funkadelic/ha-acwd/compare/v1.0.26...v1.0.27
[1.0.26]: https://github.com/funkadelic/ha-acwd/compare/v1.0.25...v1.0.26
[1.0.25]: https://github.com/funkadelic/ha-acwd/compare/v1.0.24...v1.0.25
[1.0.24]: https://github.com/funkadelic/ha-acwd/compare/v1.0.23...v1.0.24
[1.0.23]: https://github.com/funkadelic/ha-acwd/compare/v1.0.22...v1.0.23
[1.0.22]: https://github.com/funkadelic/ha-acwd/compare/v1.0.21...v1.0.22
[1.0.21]: https://github.com/funkadelic/ha-acwd/compare/v1.0.20...v1.0.21
[1.0.20]: https://github.com/funkadelic/ha-acwd/compare/v1.0.19...v1.0.20
[1.0.19]: https://github.com/funkadelic/ha-acwd/compare/v1.0.18...v1.0.19
[1.0.18]: https://github.com/funkadelic/ha-acwd/compare/v1.0.17...v1.0.18
[1.0.17]: https://github.com/funkadelic/ha-acwd/compare/v1.0.16...v1.0.17
[1.0.16]: https://github.com/funkadelic/ha-acwd/compare/v1.0.15...v1.0.16
[1.0.15]: https://github.com/funkadelic/ha-acwd/compare/v1.0.14...v1.0.15
[1.0.14]: https://github.com/funkadelic/ha-acwd/compare/v1.0.13...v1.0.14
[1.0.13]: https://github.com/funkadelic/ha-acwd/compare/v1.0.12...v1.0.13
[1.0.12]: https://github.com/funkadelic/ha-acwd/compare/v1.0.11...v1.0.12
[1.0.11]: https://github.com/funkadelic/ha-acwd/compare/v1.0.10...v1.0.11
[1.0.10]: https://github.com/funkadelic/ha-acwd/compare/v1.0.9...v1.0.10
[1.0.9]: https://github.com/funkadelic/ha-acwd/compare/55a4955...v1.0.9
[1.0.8]: https://github.com/funkadelic/ha-acwd/compare/v1.0.7...55a4955
[1.0.7]: https://github.com/funkadelic/ha-acwd/compare/v1.0.6...v1.0.7
[1.0.6]: https://github.com/funkadelic/ha-acwd/compare/v1.0.5...v1.0.6
[1.0.5]: https://github.com/funkadelic/ha-acwd/compare/v1.0.4...v1.0.5
[1.0.4]: https://github.com/funkadelic/ha-acwd/compare/v1.0.3...v1.0.4
[1.0.3]: https://github.com/funkadelic/ha-acwd/compare/v1.0.2...v1.0.3
[1.0.2]: https://github.com/funkadelic/ha-acwd/compare/v1.0.1...v1.0.2
[1.0.1]: https://github.com/funkadelic/ha-acwd/compare/v1.0.0...v1.0.1
[1.0.0]: https://github.com/funkadelic/ha-acwd/releases/tag/v1.0.0
