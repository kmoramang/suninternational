from __future__ import annotations

from pydantic import BaseModel, ConfigDict, Field, StrictBool, StrictStr

type PreferenceMap = dict[str, bool | str]


class Preferences(BaseModel):
    model_config = ConfigDict(extra="forbid")

    email: StrictBool
    sms: StrictBool
    push: StrictBool
    marketing_consent: StrictBool
    language: StrictStr = Field(
        min_length=2,
        max_length=35,
        pattern=r"^[A-Za-z]{2,3}(?:-[A-Za-z0-9]{2,8})*$",
    )
