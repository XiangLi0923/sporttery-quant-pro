"""Sporttery getMatchFeatureV1 windows, shared by the model and evidence view."""


def form_records(feature):
    # "each" is the two teams' separate schedules. Without it the fixture
    # must involve both teams. "same" additionally fixes the home/away roles.
    def window(key):
        value = feature.get(key)
        if not isinstance(value, dict):
            return {}
        if "totalLegCnt" in value:
            count = str(value["totalLegCnt"])
            if not count.isdecimal() or int(count) == 0:
                return {}
        return value

    return {
        "overall": window("eachHomeAway"),
        "venue": window("eachSameHomeAway"),
        "meetings": window("last"),
        "venue_meetings": window("sameHomeAway"),
    }
