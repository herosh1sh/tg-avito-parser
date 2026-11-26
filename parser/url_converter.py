"""Convert Avito web URLs to API URLs."""
import re
from urllib.parse import urlparse, parse_qs, urlencode, urlunparse
from typing import Optional


class AvitoUrlConverter:
    """Convert Avito catalog/search URLs to API endpoints."""

    # Base API URL
    API_BASE = "https://www.avito.ru/web/1/js/items"

    # Known category IDs mapping (partial)
    CATEGORY_MAP = {
        "kvartiry": 24,
        "avtomobili": 9,
        "telefony": 16,
        "noutbuki": 98,
        "odezhda": 82,
        "dom_i_sad": 11,
        "sport_i_otdyh": 18,
        "knigi": 31,
        "zhivotnye": 122,
        "rabota": 106,
        "uslugi": 107,
        "nedvizhimost": 24,
        "transport": 9,
        "elektronika": 16,
        "hobbi_i_razvlecheniya": 81,
        "dlya_doma": 11,
        "lichnye_veshchi": 82,
        "muzykalnye_instrumenty": 81,
        "kollektsionirovanie": 81,
        "ovoshchi_i_frukty": 11,
        "stroitelstvo_i_remont": 11,
        "oborudovanie_dlya_biznesa": 108,
        "gotoviy_biznes": 108,
        "franchiizi": 108,
    }

    # Location IDs for major cities
    LOCATION_MAP = {
        "moskva": 621540,
        "sankt-peterburg": 653240,
        "ekaterinburg": 637640,
        "novosibirsk": 644840,
        "kazan": 637040,
        "nizhniy_novgorod": 638140,
        "chelyabinsk": 635540,
        "samara": 642840,
        "omsk": 639440,
        "rostov-na-donu": 642540,
        "ufa": 644640,
        "krasnoyarsk": 636340,
        "perm": 640040,
        "voronezh": 633340,
        "volgograd": 634040,
        "krasnodar": 636740,
        "saratov": 643040,
        "tyumen": 644240,
        "tobolsk": 644240,
        "izhevsk": 634940,
        "barnaul": 631340,
        "ulan-ude": 645440,
        "irkutsk": 635340,
        "habarovsk": 635740,
        "vladivostok": 633540,
        "makhachkala": 636640,
        "tomsk": 643940,
        "orenburg": 639940,
        "kemerovo": 635940,
        "novokuznetsk": 639040,
        "ryazan": 642340,
        "astrahan": 631240,
        "naberezhnye_chelny": 637040,
        "penza": 640440,
        "lipetsk": 637340,
        "kirov": 636240,
        "cheboksary": 635540,
        "balakovo": 631240,
        "kaliningrad": 635840,
        "tula": 643740,
        "kurgan": 636940,
        "kursk": 636940,
        "sevastopol": 644440,
        "sochi": 635040,
        "stavropol": 643440,
        "smolensk": 643240,
        "kaluga": 635740,
        "chita": 633140,
        "vladimir": 633240,
        "arhangelsk": 630940,
        "murmansk": 638340,
        "vologda": 633640,
    }

    def __init__(self):
        self.category_id: Optional[int] = None
        self.location_id: Optional[int] = None
        self.params: dict = {}

    def convert(self, url: str) -> str:
        """
        Convert Avito web URL to API URL.

        Args:
            url: Avito web URL (e.g., https://www.avito.ru/moskva/kvartiry/prodam)

        Returns:
            API URL for fetching items
        """
        parsed = urlparse(url)
        path_parts = [p for p in parsed.path.split("/") if p]

        # Extract location and category from path
        self._parse_path(path_parts)

        # Parse query parameters
        query_params = parse_qs(parsed.query, keep_blank_values=True)

        # Build API query parameters
        api_params = self._build_api_params(query_params)

        # Construct API URL
        api_url = urlunparse((
            "https",
            "www.avito.ru",
            "/web/1/js/items",
            "",
            urlencode(api_params, doseq=True),
            ""
        ))

        return api_url

    def _parse_path(self, path_parts: list) -> None:
        """Parse path to extract location and category."""
        # Expected patterns:
        # /{location}/{category}/{action} (e.g., /moskva/kvartiry/prodam)
        # /{location}/{category} (e.g., /moskva/avtomobili)
        # /{category} (e.g., /avtomobili)

        if len(path_parts) >= 2:
            # Check if first part is a location
            location_candidate = path_parts[0].lower()
            if location_candidate in self.LOCATION_MAP:
                self.location_id = self.LOCATION_MAP[location_candidate]
                category_candidate = path_parts[1].lower()
                self.category_id = self.CATEGORY_MAP.get(category_candidate)
            else:
                # First part might be category
                self.category_id = self.CATEGORY_MAP.get(location_candidate)

        elif len(path_parts) == 1:
            # Only category
            self.category_id = self.CATEGORY_MAP.get(path_parts[0].lower())

    def _build_api_params(self, query_params: dict) -> list:
        """Build API query parameters from web query params."""
        params = []

        # Required parameters
        if self.category_id:
            params.append(("categoryId", str(self.category_id)))
        else:
            params.append(("categoryId", "0"))  # Will be determined by Avito

        if self.location_id:
            params.append(("locationId", str(self.location_id)))

        params.append(("cd", "0"))
        params.append(("p", "1"))  # Page will be overridden per request
        params.append(("verticalCategoryId", "1"))
        params.append(("rootCategoryId", "4"))
        params.append(("localPriority", "0"))
        params.append(("updateListOnly", "true"))

        # Feature flags (matching browser request)
        features = {
            "imageAspectRatio": "1:1",
            "noPlaceholders": "true",
            "justSpa": "true",
            "responsive": "true",
            "useReload": "true",
            "stickyCatalogFilters": "false",
            "simpleCounters": "true",
            "isRatingExperiment": "true",
            "ivaItemRedesign": "true",
            "isShowWithPhotoFilter": "false",
            "reverseVisualRubricator": "false",
            "isReInterestingHouseAb": "false",
            "jobsConsentDisclaimer": "false",
            "altViewedBadgeDesktopAb": "false",
            "isHideRecommendationsInfinite": "false",
            "shouldSendRreLayoutEvents": "false",
            "isRedesignZhkSerp": "false",
            "isHotelsSnippetRedesign": "false",
            "suggestParams[categoryID]": str(self.category_id or 0),
            "suggestParams[locationID]": str(self.location_id or 0),
            "suggestParams[presentationType]": "serp",
        }

        for key, value in features.items():
            params.append((f"features[{key}]", value))

        # Map web query params to API params
        param_mapping = {
            "p": "p",  # page
            "q": "q",  # search query
            "radius": "radius",  # search radius
            "min_price": "params[1]",  # min price
            "max_price": "params[2]",  # max price
        }

        for web_key, api_key in param_mapping.items():
            if web_key in query_params:
                values = query_params[web_key]
                for v in values:
                    params.append((api_key, v))

        # Handle additional params from query (params[XXX]=value)
        for key, values in query_params.items():
            if key.startswith("params[") or key.startswith("p[") or key == "f":
                for v in values:
                    params.append((key, v))

        return params

    def get_api_url_for_page(self, api_url: str, page: int) -> str:
        """Get API URL for specific page."""
        parsed = urlparse(api_url)
        query_params = parse_qs(parsed.query, keep_blank_values=True)

        # Replace page parameter
        query_params["p"] = [str(page)]
        query_params["page"] = [str(page)]

        new_query = urlencode(query_params, doseq=True)
        return urlunparse((
            parsed.scheme,
            parsed.netloc,
            parsed.path,
            parsed.params,
            new_query,
            parsed.fragment
        ))