# Koito for Home Assistant

<picture>
  <source media="(prefers-color-scheme: dark)" srcset="custom_components/koito/brand/dark_logo.png">
  <source media="(prefers-color-scheme: light)" srcset="custom_components/koito/brand/logo.png">
  <img alt="Koito" src="custom_components/koito/brand/logo.png">
</picture>

Connect your self-hosted [Koito](https://github.com/gabehf/Koito) server to Home Assistant to monitor listening statistics, top artists, albums and tracks, and what is currently playing.

## Installation

Requires Home Assistant 2026.11.0 or newer.

### Marketplace

Once this repository is public, open **Settings → Marketplace**, choose **Add from link**, and enter `https://github.com/ryanep/ha-koito`. Install Koito.

### Manual installation

If using a private checkout, copy the entire `custom_components/koito` directory into your Home Assistant configuration directory so that `custom_components/koito/manifest.json` exists there. Restart Home Assistant.

## Setup

Your server must expose Koito's web API and be reachable from Home Assistant.

1. Open your Koito server in a browser.
2. Open **Settings** and sign in on the **Account** tab.
3. Reopen **Settings**, select **API Keys**, and copy an API key or create a dedicated key for Home Assistant.
4. In Home Assistant, open **Settings → Devices & services → Add integration**, then search for **Koito**.
5. Enter your Koito server's base URL (for example, `https://koito.example.com`), including its port if needed, and your API key.

[![Add Koito to Home Assistant](https://my.home-assistant.io/badges/config_flow_start.svg)](https://my.home-assistant.io/redirect/config_flow_start/?domain=koito)

The integration only makes read requests, but the API key can also allow writes to your server. Keep it private.

The API key is validated during configuration and reauthentication, including on servers where listening statistics are public.

## Sensors

- Plays, minutes listened, unique tracks, unique albums, and unique artists.
- Top artist, top album, and top track, each showing the leading result.
- Currently playing track, displayed as `Artist - Track`, with separate `artist` and `title` attributes.

Top album and track entities expose separate `title` and `artists` attributes. Artwork is available through `entity_picture` and `image_url` when supplied by Koito. Missing ranked items have an unknown state.

## Data updates and limitations

Home Assistant polls every minute. Statistics and rankings use all-time data. Each refresh requests summary (including rankings) and now-playing concurrently. Server-requested backoff postpones the next scheduled refresh. The integration provides no polling/timeframe options or custom actions.

Now playing is cached by Koito for the track's duration when known, or 10 minutes by default. It can therefore continue reporting a track after playback stops. Home Assistant also needs to wait for its next poll. A transport or payload failure of the optional now-playing endpoint makes the track sensor unknown; other statistics remain available. Authentication and server backoff failures apply to the whole refresh. A rejected API key triggers reauthentication.

## Troubleshooting

For connection errors, verify that Home Assistant can reach the server URL and that the server exposes the summary and now-playing endpoints. For an authentication error, generate a replacement key and complete the reauthentication form on the integrations page. Requests and the complete refresh time out after 10 seconds; a playback-only deadline preserves summary data already received.

## Removal

Remove Koito from **Settings → Devices & services**. This removes its entities from Home Assistant without changing your listening history or revoking your API key. You can then uninstall its files through Marketplace, or remove the manually installed `custom_components/koito` directory and restart Home Assistant.

## Development

The integration uses the [aiokoito](https://github.com/ryanep/aiokoito) Python client. Run the tests using Python 3.14:

```sh
python3.14 -m venv .venv
source .venv/bin/activate
pip install -r requirements-test.txt
pytest
```

Originally developed in [home-assistant/core#185864](https://github.com/home-assistant/core/pull/185864), with documentation from [home-assistant.io#49085](https://github.com/home-assistant/home-assistant.io/pull/49085) and brand images from [brands#11293](https://github.com/home-assistant/brands/pull/11293).

Licensed under Apache-2.0.
