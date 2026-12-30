"""Official provider configuration download links.

Same mechanics as direct_url (HTTPS only, robots respected, no login),
with a mandatory provider label for categorization. Only use URLs a
provider publishes for public download; account-only config pages are
out of scope by design — download those yourself in a browser and use
the local_directory source instead.
"""
from adapters.direct_url import DirectUrlAdapter


class ProviderDownloadAdapter(DirectUrlAdapter):
    type_name = "provider_download"
    respect_robots_default = True
