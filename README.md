# SASE Cloud Map: Data Repository

This repo contains the data for the individual provider's displayed on [sasecloudmap.com](https://sasecloudmap.com/)

## usage

1. copy `.env.example` to `.env` and edit `.env` file with the required environment variables
2. for Browser Rendering-backed providers such as Forcepoint, use a Cloudflare token with `Browser Rendering - Edit`

If local `uv run ... --refresh` calls fail with Python TLS verification errors behind a corporate proxy, you can optionally extend the trust store:

```shell
EXTRA_CA_CERT_FILE="/path/to/corporate-ca.pem"
```

In some Python/OpenSSL 3 environments, the extra CA alone is still not enough and strict X.509 validation must also be explicitly relaxed:

```shell
RELAX_X509_STRICT=1
```

Only set these when your local environment requires them. Leave them unset in normal environments.

```shell
# refresh and update all providers
uv run provider_data/run_all.py --refresh --dev

# or run individual provider
uv run provider_data/cloudflare_geojson.py --refresh --dev

# run tests
uv run pytest tests/ -v
```

## browser rendering

- `provider_data/utils/browser_rendering.py` wraps Cloudflare Browser Rendering quick actions for reusable scraping flows
- `provider_data/forcepoint_geojson.py` uses Browser Rendering `/markdown` and stops the refresh if it cannot parse the data center table
- `BROWSER_RENDERING_API_TOKEN` is optional and falls back to `CLOUDFLARE_API_TOKEN`
- `BROWSER_RENDERING_JSON_MODEL` defaults to `workers-ai/@cf/zai-org/glm-5.2`
- `CLOUDFLARE_ACCOUNT_ID` and `R2_ACCOUNT_ID` should be bare account IDs, without a trailing `/`
- `EXTRA_CA_CERT_FILE` optionally adds a local corporate CA for Python HTTPS requests
- `RELAX_X509_STRICT=1` is a separate local-only escape hatch for OpenSSL 3 certificate strictness issues

## CDN location data

CloudFront uses AWS's [standard PoP city list](https://aws.amazon.com/cloudfront/features/#points-of-presence-pops). Embedded ISP PoPs are excluded. Its provider name is `cloudfront` and its app type is `cdn`.

Google Cloud CDN uses Google's current [cache location list](https://docs.cloud.google.com/cdn/docs/locations), including opt-in locations. Its provider name is `googlecloud` and its app type is `cdn`. The older diagram-marker JSON contains displaced coordinates and is not used.

Azure Front Door combines Microsoft's public [POP locations by metro](https://learn.microsoft.com/en-us/azure/frontdoor/edge-locations-by-region) and [POP locations by abbreviation](https://learn.microsoft.com/en-us/azure/frontdoor/edge-locations-by-abbreviation). The lists differ: the abbreviation list includes additions such as Newport and Jamnagar that the metro list omits. Both lists must resolve completely; locations resolving to the same city point produce one marker, keeping the metro list's label first. Azure US Government edge locations are excluded. Its provider name is `azure` and its app type is `cdn`.

Akamai uses the `edge` array from its [global infrastructure map JSON](https://www.akamai.com/site/en.linode-network-map.json). The CDN markers use the published city labels and coordinates. Its provider name is `akamai` and its app type is `cdn`.

```shell
uv run provider_data/akamai_geojson.py --refresh
```

CloudFront, Google Cloud CDN, and Azure Front Door markers use representative city centers from [GeoNames](https://www.geonames.org/), loaded offline through [geonamescache](https://github.com/yaph/geonamescache). They are not facility coordinates. Lookups use the published country and, when provided, the US state. Unresolvable locations fail the refresh instead of disappearing from the output. AWS's country-wide Bahrain label uses its capital, Manama, as the representative point. GeoNames data is licensed under [CC BY](https://www.geonames.org/export/).

Google's Dallas/Fort Worth metro uses the midpoint of the two city centers. Changhua County uses its county seat, Changhua. Querétaro resolves to the Santiago de Querétaro metro, rather than a smaller locality with the same name elsewhere in Mexico. Azure's Needham Heights resolves to Needham, MA; Chai Wan resolves to Chai Wan Estate in Hong Kong; and Saint Denis resolves to Saint-Denis in the Paris metro. Isando uses its [GeoNames suburb point](https://www.geonames.org/994526/isando.html), which is absent from the bundled city dataset, instead of central Johannesburg.

## help

```shell
uv run provider_data/cloudflare_geojson.py -h
```

## misc

```shell
uv run ruff check --fix
uv run ruff format
```
