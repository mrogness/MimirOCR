"""DPI-independent OCR areas in the displayed, rotated PDF page coordinate space."""
from typing import Annotated

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator


class MaskRectangle(BaseModel):
    """Normalized, half-open rectangle with its origin at the page's top-left."""
    model_config = ConfigDict(extra="forbid", allow_inf_nan=False)

    x0: float = Field(ge=0, le=1)
    y0: float = Field(ge=0, le=1)
    x1: float = Field(ge=0, le=1)
    y1: float = Field(ge=0, le=1)

    @model_validator(mode="after")
    def positive_area(self):
        """Reject inverted and empty rectangles rather than guessing the intended area."""
        if self.x1 <= self.x0 or self.y1 <= self.y0:
            raise ValueError("Mask rectangles must have positive width and height")
        return self


class PageMask(BaseModel):
    """Ordered explicit text regions, or the whole page; subtract exclusions last.

    Inclusion array order is reading order. Empty inclusion means the whole page.
    """
    model_config = ConfigDict(extra="forbid")

    include: list[MaskRectangle] = Field(default_factory=list, max_length=200)
    exclude: list[MaskRectangle] = Field(default_factory=list, max_length=200)

    @field_validator("include", mode="before")
    @classmethod
    def legacy_single_region(cls, value):
        """Read earlier masks without losing their single inclusion rectangle."""
        if value is None:
            return []
        if isinstance(value, (dict, MaskRectangle)):
            return [value]
        return value


class OcrMasks(BaseModel):
    """Shared mask with complete replacements keyed by one-based source page number.

    An empty page override deliberately processes its entire page. Overrides never
    inherit future edits to the shared mask until explicitly removed.
    """
    model_config = ConfigDict(extra="forbid")

    default_mask: PageMask = Field(default_factory=PageMask)
    pages: dict[Annotated[int, Field(ge=1)], PageMask] = Field(default_factory=dict)

    def for_page(self, page_number: int) -> PageMask:
        """Resolve a zero-based domain page number to its effective mask."""
        return self.pages.get(page_number + 1, self.default_mask)
