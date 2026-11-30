"""Render light and dark skylines from the public GitHub contribution calendar."""

import argparse
from datetime import date, timedelta
from html.parser import HTMLParser
import math
from pathlib import Path
import re
from urllib.parse import quote
from urllib.request import Request, urlopen


THEMES = {
    "light": {
        "sky": ("#f5fcfa", "#daeee9"),
        "edge": "#b9d9d2",
        "ink": "#153c34",
        "muted": "#446960",
        "lot": "#c4ded6",
        "roofs": ("#9bccbf", "#7ebdae", "#64ad9d", "#95dccc"),
    },
    "dark": {
        "sky": ("#122927", "#214543"),
        "edge": "#456e69",
        "ink": "#e7faf5",
        "muted": "#b2d7cf",
        "lot": "#315754",
        "roofs": ("#66a79d", "#76beb2", "#8ad2c3", "#aaebde"),
    },
}

DAY_ID = "contribution-day-component-"
COUNT = re.compile(r"(No|[\d,]+)\s+contributions?\s+on\b")
WIDTH, HEIGHT = 900, 466
DAY_SPACING = 10.15
DIAGONAL_SPACING = DAY_SPACING * math.tan(math.radians(30))


class PublicCalendar(HTMLParser):
    def __init__(self):
        super().__init__()
        self.dates = {}
        self.counts = {}
        self.tooltip = None
        self.tooltip_text = []

    def handle_starttag(self, tag, attributes):
        attrs = dict(attributes)
        cell = attrs.get("id", "")
        if tag == "td" and cell.startswith(DAY_ID):
            self.dates[cell] = date.fromisoformat(attrs["data-date"])
        if tag == "tool-tip" and attrs.get("for", "").startswith(DAY_ID):
            self.tooltip = attrs["for"]
            self.tooltip_text = []

    def handle_data(self, data):
        if self.tooltip is not None:
            self.tooltip_text.append(data)

    def handle_endtag(self, tag):
        if tag == "tool-tip" and self.tooltip is not None:
            match = COUNT.match("".join(self.tooltip_text).strip())
            if match:
                value = match[1].replace(",", "")
                self.counts[self.tooltip] = 0 if value == "No" else int(value)
            self.tooltip = None

    def days(self):
        if self.dates.keys() != self.counts.keys():
            raise ValueError("GitHub returned days without public contribution counts")
        days = sorted((day, self.counts[cell]) for cell, day in self.dates.items())
        if not 364 <= len(days) <= 371 or any(
            after - before != timedelta(days=1)
            for (before, _), (after, _) in zip(days, days[1:])
        ):
            raise ValueError("GitHub did not return a complete rolling-year calendar")
        return days


def public_days(login):
    request = Request(
        f"https://github.com/users/{quote(login, safe='')}/contributions",
        headers={"Accept-Language": "en-US", "User-Agent": "ContributionCity/1.0"},
    )
    with urlopen(request, timeout=20) as response:
        calendar = PublicCalendar()
        calendar.feed(response.read().decode("utf-8"))
        calendar.close()
    return calendar.days()


# Projection and height scale adapted from create3DContrib in
# https://github.com/yoshi389111/github-profile-3d-contrib
#
# MIT License
# (c) 2021 SATO, Yoshiyuki
#
# Permission is hereby granted, free of charge, to any person obtaining a copy
# of this software and associated documentation files (the "Software"), to deal
# in the Software without restriction, including without limitation the rights
# to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
# copies of the Software, and to permit persons to whom the Software is
# furnished to do so, subject to the following conditions:
#
# The above copyright notice and this permission notice shall be included in all
# copies or substantial portions of the Software.
#
# THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
# IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
# FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
# AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
# LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
# OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
# SOFTWARE.


def project(week, weekday):
    return 320 + (week - weekday) * DAY_SPACING, 91 + (week + weekday) * DIAGONAL_SPACING


def tower_height(count):
    return 3 + 144 * math.log10(1 + count / 20)


def footprint(left, back, right, front):
    return [project(left, back), project(right, back), project(right, front), project(left, front)]


def path_data(points):
    return "M" + " ".join(f"{x:.1f},{y:.1f}" for x, y in points) + "Z"


def face(points, fill):
    return f'<path fill="{fill}" d="{path_data(points)}"/>'


def shade(color, brightness):
    channels = (int(color[index:index + 2], 16) for index in (1, 3, 5))
    return "#" + "".join(f"{round(channel * brightness):02x}" for channel in channels)


def block(ground, height, colors):
    roof = [(x, y - height) for x, y in ground]
    return "".join([
        face([roof[1], roof[2], ground[2], ground[1]], colors[2]),
        face([roof[2], roof[3], ground[3], ground[2]], colors[1]),
        face(roof, colors[0]),
    ])


def building(week, weekday, day, count, peak_height, scale, roofs):
    height = tower_height(count)
    roof = roofs[min(3, int(4 * height / peak_height))]
    ground = footprint(week + .05, weekday + .05, week + .95, weekday + .95)
    walls = block(ground, height * scale, (roof, shade(roof, .83), shade(roof, .66)))
    delay = round(week * .014, 3)
    activity = "contribution" if count == 1 else "contributions"
    return (
        f'<g class="building" style="--delay:{delay}s">'
        f'<title>{count} {activity} on {day.isoformat()}</title>{walls}</g>'
    )


def render(days, theme):
    colors = THEMES[theme]
    first, last = days[0][0], days[-1][0]
    start = first - timedelta(days=(first.weekday() + 1) % 7)
    cells = [(*divmod((day - start).days, 7), day, count) for day, count in days]
    peak = max(count for _, _, _, count in cells)
    peak_height = tower_height(peak)
    active = sum(count > 0 for _, _, _, count in cells)
    period = f"{first:%b %Y} to {last:%b %Y}"
    # Preserve the isometric angles and keep the tallest roofs inside the card.
    scale = min(1, min(
        (project(week, weekday)[1] - 24) / tower_height(count)
        for week, weekday, _, count in cells
    ))
    lots = "".join(
        path_data(footprint(week + .05, weekday + .05, week + .95, weekday + .95))
        for week, weekday, _, _ in cells
    )
    buildings = "\n  ".join(
        building(week, weekday, day, count, peak_height, scale, colors["roofs"])
        for week, weekday, day, count in sorted(cells, key=lambda cell: project(*cell[:2])[1])
        if count > 0
    )
    sky_start, sky_end = colors["sky"]
    return f'''<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 {WIDTH} {HEIGHT}" width="{WIDTH}" height="{HEIGHT}" role="img" aria-labelledby="title description">
<title id="title">Contribution City</title>
<desc id="description">{active} active days from {period}. The busiest day had {peak} contributions. Taller buildings mark more contributions.</desc>
<defs>
  <linearGradient id="sky" x2="0" y2="1">
    <stop stop-color="{sky_start}"/><stop offset="1" stop-color="{sky_end}"/>
  </linearGradient>
</defs>
<style>
  @media (prefers-reduced-motion: no-preference) {{
    .building {{ transform-box: fill-box; transform-origin: center bottom; animation: rise .6s ease-out var(--delay) both; }}
    @keyframes rise {{ from {{ transform: scaleY(.1); opacity: .45; }} to {{ transform: scaleY(1); opacity: 1; }} }}
  }}
</style>
<rect x=".5" y=".5" width="{WIDTH - 1}" height="{HEIGHT - 1}" rx="18" fill="url(#sky)" stroke="{colors['edge']}"/>
<g font-family="system-ui,sans-serif">
  <text x="36" y="53" fill="{colors['ink']}" font-size="26" font-weight="700">Contribution City</text>
  <text x="36" y="115" fill="{colors['ink']}" font-size="52" font-weight="700">{active}</text>
  <text x="37" y="145" fill="{colors['muted']}" font-size="20" font-weight="600">active days</text>
  <text x="37" y="183" fill="{colors['muted']}" font-size="16">Busiest day · {peak}</text>
  <text x="37" y="213" fill="{colors['muted']}" font-size="16">{period}</text>
  <path fill="{colors['lot']}" d="{lots}"/>
  {buildings}
</g>
</svg>
'''


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("login", help="GitHub username")
    parser.add_argument("output", nargs="?", type=Path, default=Path("assets"))
    args = parser.parse_args()

    days = public_days(args.login)
    images = {
        args.output / f"contribution-city{suffix}.svg": render(days, theme)
        for theme, suffix in (("light", ""), ("dark", "-dark"))
    }
    args.output.mkdir(parents=True, exist_ok=True)
    for path, svg in images.items():
        path.write_text(svg, encoding="utf-8")


if __name__ == "__main__":
    main()
