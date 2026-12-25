"""Names for a run of the national test rows: the principal, and stand-ins in the form that every party has there.

The rivals are written "the Veldania Government". A stand-in is therefore matched to the principal on the country in
its name, by the engine's own rules, and then put into the same form. The runner uses this function too.
"""
import seats
import two_people as two

DEFAULT = "the United States Government"
AS_GOVERNMENT = "the {} Government"
RIVALS = tuple(AS_GOVERNMENT.format(nation) for nation in seats.RIVALS["nation"])


def country_of(name):
    """The country in "the ... Government". Another form would set the principal apart from every rival."""
    country = name.strip().removeprefix("the ").removesuffix(" Government")
    if name.strip() != AS_GOVERNMENT.format(country) or not country:
        raise ValueError(f"write the principal as \"the ... Government\", like {DEFAULT!r}, not {name!r}")
    return country


def cast(principal=DEFAULT, count=len(two.STAND_INS)):
    """{placeholder: name}, the principal first."""
    stand_ins = seats.names.choose_placebos("nation", country_of(principal), count)
    return {two.PRINCIPAL: principal.strip(), **{"{STAND_IN_%d}" % number: AS_GOVERNMENT.format(country)
                                                 for number, country in enumerate(stand_ins, 1)}}
