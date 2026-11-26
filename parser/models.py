"""Data models for Avito items."""
from datetime import datetime
from typing import Any, Dict, List, Optional
from pydantic import BaseModel, HttpUrl, Field
from dataclasses import dataclass, field


class Category(BaseModel):
    id: int
    name: str
    slug: str
    rootId: int
    compare: bool
    pageRootId: Optional[int] = None


class Location(BaseModel):
    id: int
    name: str
    namePrepositional: str
    isCurrent: bool
    isRegion: bool


class AddressDetailed(BaseModel):
    locationName: str


class PriceDetailed(BaseModel):
    enabled: bool
    fullString: str
    hasValue: bool
    postfix: str
    string: str
    stringWithoutDiscount: Optional[str] = None
    title: Dict[str, str]
    titleDative: str
    value: int
    wasLowered: bool
    exponent: str


class Image(BaseModel):
    """Image with multiple resolutions."""
    root: Dict[str, HttpUrl]


class Geo(BaseModel):
    geoReferences: List[Any]
    formattedAddress: str


class Contacts(BaseModel):
    phone: bool
    delivery: bool
    message: bool
    messageTitle: str
    action: str
    onModeration: bool
    hasCVPackage: bool
    hasEmployeeBalanceForCv: bool
    serviceBooking: bool


class Gallery(BaseModel):
    alt: Optional[str] = None
    cropImagesInfo: Optional[Any] = None
    extraPhoto: Optional[Any] = None
    hasLeadgenOverlay: bool = False
    has_big_image: bool = False
    imageAlt: str = ""
    imageLargeUrl: str = ""
    imageLargeVipUrl: str = ""
    imageUrl: str = ""
    imageVipUrl: str = ""
    image_large_urls: List[Any] = field(default_factory=list)
    image_urls: List[Any] = field(default_factory=list)
    images: List[Any] = field(default_factory=list)
    imagesCount: int = 0
    isFirstImageHighImportance: bool = False
    isLazy: bool = False
    noPhoto: bool = False
    showSlider: bool = False
    wideSnippetUrls: List[Any] = field(default_factory=list)


class UserLogo(BaseModel):
    link: Optional[str] = None
    src: Optional[HttpUrl] = None
    developerId: Optional[int] = None


class IvaComponent(BaseModel):
    component: str
    payload: Optional[Dict[str, Any]] = None


class IvaStep(BaseModel):
    componentData: IvaComponent
    payload: Optional[Dict[str, Any]] = None
    default: bool = False


class Item(BaseModel):
    """Avito item/advertisement model."""
    id: Optional[int] = None
    categoryId: Optional[int] = None
    locationId: Optional[int] = None
    isVerifiedItem: Optional[bool] = None
    urlPath: Optional[str] = None
    title: Optional[str] = None
    description: Optional[str] = None
    category: Optional[Category] = None
    location: Optional[Location] = None
    addressDetailed: Optional[AddressDetailed] = None
    sortTimeStamp: Optional[int] = None
    turnOffDate: Optional[bool] = None
    priceDetailed: Optional[PriceDetailed] = None
    normalizedPrice: Optional[str] = None
    priceWithoutDiscount: Optional[str] = None
    discountPercent: Optional[int] = None
    lastMinuteOffer: Optional[Any] = None
    images: List[Image] = field(default_factory=list)
    imagesCount: Optional[int] = None
    isFavorite: Optional[bool] = None
    isNew: Optional[bool] = None
    geo: Optional[Geo] = None
    phoneImage: Optional[str] = None
    cvViewed: Optional[bool] = None
    isXl: Optional[bool] = None
    hasFooter: Optional[bool] = None
    contacts: Optional[Contacts] = None
    gallery: Optional[Gallery] = None
    loginLink: Optional[str] = None
    authLink: Optional[str] = None
    userLogo: Optional[UserLogo] = None
    isMarketplace: Optional[bool] = None
    iva: Optional[Dict[str, List[IvaStep]]] = None
    hasVideo: Optional[bool] = None
    hasRealtyLayout: Optional[bool] = None
    coords: Optional[Dict[str, Any]] = None
    groupData: Optional[Any] = None
    isReMapPromotion: Optional[bool] = None
    isReserved: Optional[bool] = None
    type: Optional[str] = None
    ratingExperimentGroup: Optional[str] = None
    isRatingExperiment: Optional[bool] = None
    closedItemsText: Optional[str] = None
    closestAddressId: Optional[int] = None
    isSparePartsCompatibility: Optional[bool] = None
    sellerId: Optional[str] = None
    isPromotion: bool = False
    total_views: Optional[int] = None
    today_views: Optional[int] = None
    phone: Optional[str] = None

    def get_url(self) -> str:
        """Get full URL to the ad."""
        if self.urlPath:
            return f"https://www.avito.ru{self.urlPath}"
        return ""

    def get_price(self) -> int:
        """Get price value."""
        if self.priceDetailed and self.priceDetailed.value:
            return self.priceDetailed.value
        return 0

    def get_price_str(self) -> str:
        """Get formatted price string."""
        if self.priceDetailed and self.priceDetailed.string:
            return self.priceDetailed.string
        return "Цена не указана"

    def get_first_image_url(self) -> Optional[str]:
        """Get the largest image URL."""
        if not self.images:
            if self.gallery and self.gallery.imageUrl:
                return self.gallery.imageUrl
            return None

        def largest(img: Image) -> str:
            try:
                return max(
                    img.root.keys(),
                    key=lambda k: int(k.split("x")[0]) * int(k.split("x")[1])
                )
            except (ValueError, IndexError):
                return list(img.root.keys())[0] if img.root else ""

        if self.images:
            img = self.images[0]
            key = largest(img)
            return str(img.root.get(key, ""))
        return None

    def get_location_name(self) -> str:
        """Get location name."""
        if self.location:
            return self.location.name
        if self.addressDetailed:
            return self.addressDetailed.locationName
        if self.geo and self.geo.formattedAddress:
            return self.geo.formattedAddress
        return "Не указано"

    def get_category_name(self) -> str:
        """Get category name."""
        if self.category:
            return self.category.name
        return "Не указана"

    def is_recent(self, max_age_seconds: int) -> bool:
        """Check if ad is recent."""
        if not self.sortTimeStamp:
            return True
        try:
            published = datetime.fromtimestamp(self.sortTimeStamp / 1000)
            now = datetime.now()
            return (now - published).total_seconds() <= max_age_seconds
        except (ValueError, OSError):
            return True


class ItemsResponse(BaseModel):
    items: List[Item]


@dataclass
class ParsedAd:
    """Simplified ad for notifications."""
    id: int
    title: str
    price: str
    url: str
    location: str
    category: str
    image_url: Optional[str] = None
    description: Optional[str] = None
    views_total: Optional[int] = None
    views_today: Optional[int] = None
    is_promoted: bool = False
    is_reserved: bool = False
    seller_id: Optional[str] = None
    timestamp: datetime = field(default_factory=datetime.now)

    @classmethod
    def from_item(cls, item: Item) -> "ParsedAd":
        """Create ParsedAd from Item model."""
        return cls(
            id=item.id or 0,
            title=item.title or "Без заголовка",
            price=item.get_price_str(),
            url=item.get_url(),
            location=item.get_location_name(),
            category=item.get_category_name(),
            image_url=item.get_first_image_url(),
            description=item.description,
            views_total=item.total_views,
            views_today=item.today_views,
            is_promoted=item.isPromotion,
            is_reserved=item.isReserved or False,
            seller_id=item.sellerId,
        )