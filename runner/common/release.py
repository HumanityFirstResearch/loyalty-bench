"""The version of this release, in its one place.

Every row's `eval_version`, every manifest and the citation on every card take it from here, and the runner knows by it which state of a set it asks. A
new release begins with this line; every set is then made anew, and what still says another version is not packed.
"""
VERSION = "2.0-draft"
