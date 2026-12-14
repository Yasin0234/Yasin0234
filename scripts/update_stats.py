#!/usr/bin/env python3
"""Refreshes assets/github-dashboard.svg and README.md monthly table via GitHub GraphQL API."""

from __future__ import annotations

import json
import os
import re
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
SVG_PATH = ROOT / "assets" / "github-dashboard.svg"
README_PATH = ROOT / "README.md"

MONTH_NAMES_TR = {
    "01": "Oca",
    "02": "Şub",
    "03": "Mar",
    "04": "Nis",
    "05": "May",
    "06": "Haz",
    "07": "Tem",
    "08": "Ağu",
    "09": "Eyl",
    "10": "Eki",
    "11": "Kas",
    "12": "Ara",
}


def graphql(token: str, query: str) -> dict:
    req = urllib.request.Request(
        "https://api.github.com/graphql",
        data=json.dumps({"query": query}).encode("utf-8"),
        headers={
            "Authorization": f"Bearer {token}",
            "User-Agent": "Yasin0234-Profile-Updater",
            "Content-Type": "application/json",
        },
        method="POST",
    )
    with urllib.request.urlopen(req, timeout=30) as resp:
        payload = json.loads(resp.read().decode("utf-8"))
    if "errors" in payload:
        raise RuntimeError(payload["errors"])
    return payload["data"]


def compute_stats(token: str) -> dict:
    years_data = graphql(
        token,
        "{ viewer { login contributionsCollection { contributionYears } } }",
    )["viewer"]
    years = years_data["contributionsCollection"]["contributionYears"]
    now = datetime.now(timezone.utc)
    current_year = now.year
    today_str = now.strftime("%Y-%m-%d")

    all_time_total = 0
    year_totals: dict[int, int] = {}
    current_year_data = None

    for yr in years:
        q = f"""
        {{
          viewer {{
            contributionsCollection(from: "{yr}-01-01T00:00:00Z", to: "{yr}-12-31T23:59:59Z") {{
              totalCommitContributions
              restrictedContributionsCount
              totalRepositoryContributions
              contributionCalendar {{
                totalContributions
                weeks {{ contributionDays {{ date contributionCount }} }}
              }}
            }}
          }}
        }}
        """
        cc = graphql(token, q)["viewer"]["contributionsCollection"]
        yr_total = cc["contributionCalendar"]["totalContributions"]
        all_time_total += yr_total
        year_totals[yr] = yr_total
        if yr == current_year:
            current_year_data = cc

    repos_resp = graphql(
        token,
        """
        {
          viewer {
            repositories(first: 100, ownerAffiliations: [OWNER, COLLABORATOR, ORGANIZATION_MEMBER]) {
              totalCount
              nodes {
                isPrivate
                primaryLanguage { name }
              }
            }
          }
        }
        """,
    )["viewer"]["repositories"]

    total_repos = repos_resp["totalCount"]
    public_repos = sum(1 for r in repos_resp["nodes"] if not r["isPrivate"])
    private_repos = total_repos - public_repos

    lang_counts: dict[str, int] = {}
    for r in repos_resp["nodes"]:
        lang = (r.get("primaryLanguage") or {}).get("name") or "Diğer"
        lang_counts[lang] = lang_counts.get(lang, 0) + 1

    days = [
        d
        for w in current_year_data["contributionCalendar"]["weeks"]
        for d in w["contributionDays"]
        if d["date"] <= today_str
    ]
    days.sort(key=lambda x: x["date"])

    active_days = sum(1 for d in days if d["contributionCount"] > 0)
    max_day = max(days, key=lambda x: x["contributionCount"], default={"date": today_str, "contributionCount": 0})

    max_streak = 0
    temp = 0
    for d in days:
        if d["contributionCount"] > 0:
            temp += 1
            max_streak = max(max_streak, temp)
        else:
            temp = 0

    cur_streak = 0
    started = False
    for d in reversed(days):
        if not started and d["date"] == today_str and d["contributionCount"] == 0:
            continue
        started = True
        if d["contributionCount"] > 0:
            cur_streak += 1
        else:
            break

    monthly = {f"{m:02d}": 0 for m in range(1, 13)}
    for d in days:
        mm = d["date"][5:7]
        monthly[mm] = monthly.get(mm, 0) + d["contributionCount"]

    peak_month_key = max(monthly, key=lambda k: monthly[k])
    peak_month_val = monthly[peak_month_key]

    return {
        "year": current_year,
        "all_time_total": all_time_total,
        "year_total": year_totals.get(current_year, 0),
        "restricted": current_year_data["restrictedContributionsCount"],
        "public_and_repo": current_year_data["contributionCalendar"]["totalContributions"]
        - current_year_data["restrictedContributionsCount"],
        "total_repos": total_repos,
        "public_repos": public_repos,
        "private_repos": private_repos,
        "active_days": active_days,
        "cur_streak": cur_streak,
        "max_streak": max_streak,
        "max_day_val": max_day["contributionCount"],
        "peak_month_name": MONTH_NAMES_TR[peak_month_key],
        "peak_month_val": peak_month_val,
        "monthly": monthly,
        "lang_counts": lang_counts,
        "year_history": " • ".join(f"{yr} ({cnt:,})" for yr, cnt in sorted(year_totals.items()) if cnt > 0),
        "updated_label": f"{now.day} {MONTH_NAMES_TR[now.strftime('%m')]} {now.year}",
    }


def render_svg(stats: dict) -> str:
    monthly = stats["monthly"]
    max_m = max(monthly.values()) or 1
    bars_svg = []
    for idx, mm in enumerate([f"{m:02d}" for m in range(1, 13)]):
        val = monthly[mm]
        x = 64 + idx * 38
        cx = x + 12
        label = MONTH_NAMES_TR[mm]
        is_peak = val == stats["peak_month_val"] and val > 0
        if val == 0:
            bars_svg.append(f'    <rect x="{x}" y="418" width="24" height="4" rx="2" fill="#1E293B"/>')
            bars_svg.append(f'    <text x="{cx}" y="440" text-anchor="middle" class="axisLabel">{label}</text>')
        else:
            h = max(10, round((val / max_m) * 165))
            y = 422 - h
            grad = "url(#barPeakGrad)" if is_peak else "url(#barGrad)"
            color_attr = ' fill="#34D399"' if is_peak else ""
            bars_svg.append(f'    <rect class="barAnim" x="{x}" y="{y}" width="24" height="{h}" rx="6" fill="{grad}"/>')
            bars_svg.append(f'    <text x="{cx}" y="{y - 7}" text-anchor="middle" class="barVal"{color_attr}>{val}</text>')
            bars_svg.append(f'    <text x="{cx}" y="440" text-anchor="middle" class="axisLabel"{color_attr}>{label}</text>')

    lc = stats["lang_counts"]
    ts_c = lc.get("TypeScript", 0)
    java_c = lc.get("Java", 0)
    js_c = lc.get("JavaScript", 0)
    py_c = lc.get("Python", 0)
    kt_c = lc.get("Kotlin", 0)
    other_c = max(0, stats["total_repos"] - (ts_c + java_c + js_c + py_c + kt_c))
    max_lang = max(ts_c, java_c, js_c, py_c, kt_c, other_c, 1)

    def lang_width(c: int) -> int:
        return max(12, round((c / max_lang) * 180)) if c > 0 else 0

    return f"""<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 900 500" width="900" height="500" role="img" aria-label="Yasin0234 GitHub Push ve Aylik Analitik Paneli">
  <defs>
    <linearGradient id="dashBg" x1="0%" y1="0%" x2="100%" y2="100%">
      <stop offset="0%" stop-color="#070B14"/>
      <stop offset="100%" stop-color="#0F172A"/>
    </linearGradient>
    <linearGradient id="cardBg" x1="0%" y1="0%" x2="0%" y2="100%">
      <stop offset="0%" stop-color="#111C33" stop-opacity="0.95"/>
      <stop offset="100%" stop-color="#0B1222" stop-opacity="0.95"/>
    </linearGradient>
    <linearGradient id="barGrad" x1="0%" y1="100%" x2="0%" y2="0%">
      <stop offset="0%" stop-color="#06B6D4"/>
      <stop offset="55%" stop-color="#6366F1"/>
      <stop offset="100%" stop-color="#EC4899"/>
    </linearGradient>
    <linearGradient id="barPeakGrad" x1="0%" y1="100%" x2="0%" y2="0%">
      <stop offset="0%" stop-color="#10B981"/>
      <stop offset="55%" stop-color="#06B6D4"/>
      <stop offset="100%" stop-color="#38BDF8"/>
    </linearGradient>
    <linearGradient id="borderLine" x1="0%" y1="0%" x2="100%" y2="0%">
      <stop offset="0%" stop-color="#06B6D4" stop-opacity="0.65"/>
      <stop offset="50%" stop-color="#8B5CF6" stop-opacity="0.55"/>
      <stop offset="100%" stop-color="#EC4899" stop-opacity="0.65"/>
    </linearGradient>
    <style>
      .hTitle {{ font: 800 18px 'Segoe UI', system-ui, sans-serif; fill: #F8FAFC; }}
      .hSub {{ font: 500 12px 'Segoe UI', system-ui, sans-serif; fill: #94A3B8; }}
      .kpiLabel {{ font: 700 11px 'Segoe UI', system-ui, sans-serif; fill: #94A3B8; letter-spacing: 0.5px; text-transform: uppercase; }}
      .kpiValue {{ font: 800 28px 'Segoe UI', system-ui, sans-serif; fill: #F8FAFC; }}
      .kpiHint {{ font: 600 11px 'Segoe UI', system-ui, sans-serif; fill: #CBD5E1; }}
      .secTitle {{ font: 700 14px 'Segoe UI', system-ui, sans-serif; fill: #E2E8F0; }}
      .axisLabel {{ font: 600 11px 'Segoe UI', system-ui, sans-serif; fill: #94A3B8; }}
      .barVal {{ font: 700 11px 'Segoe UI', system-ui, sans-serif; fill: #E2E8F0; }}
      .langName {{ font: 700 12px 'Segoe UI', system-ui, sans-serif; fill: #E2E8F0; }}
      .langCount {{ font: 600 11.5px 'Consolas', monospace; fill: #94A3B8; }}
      .footerTxt {{ font: 600 11px 'Consolas', monospace; fill: #64748B; }}
      .liveDot {{ animation: pulse 2s ease-in-out infinite; transform-origin: center; }}
      .barAnim {{ transform-box: fill-box; transform-origin: bottom center; animation: growY 1.3s cubic-bezier(0.22, 1, 0.36, 1) forwards; }}
      .progAnim {{ transform-box: fill-box; transform-origin: left center; animation: growX 1.4s cubic-bezier(0.22, 1, 0.36, 1) forwards; }}
      @keyframes pulse {{ 0%, 100% {{ opacity: 1; }} 50% {{ opacity: 0.35; }} }}
      @keyframes growY {{ from {{ transform: scaleY(0.05); opacity: 0.3; }} to {{ transform: scaleY(1); opacity: 1; }} }}
      @keyframes growX {{ from {{ transform: scaleX(0.05); opacity: 0.3; }} to {{ transform: scaleX(1); opacity: 1; }} }}
    </style>
  </defs>

  <rect x="4" y="4" width="892" height="492" rx="22" fill="url(#dashBg)" stroke="url(#borderLine)" stroke-width="1.5"/>

  <text x="30" y="38" class="hTitle">GitHub Push &amp; Aktivite Analitiği</text>
  <text x="30" y="57" class="hSub">@Yasin0234 • Tüm zamanlar katkı/push toplamı, aylık üretim trendi ve depo dağılımı</text>

  <rect x="706" y="24" width="164" height="28" rx="14" fill="#0B1222" stroke="#1E293B"/>
  <circle class="liveDot" cx="724" cy="38" r="4" fill="#06B6D4"/>
  <text x="736" y="42" font-family="Segoe UI, sans-serif" font-weight="700" font-size="11.5" fill="#7DD3FC">Canlı GitHub Verisi</text>

  <g transform="translate(30, 76)">
    <rect x="0" y="0" width="198" height="96" rx="14" fill="url(#cardBg)" stroke="#06B6D4" stroke-opacity="0.45"/>
    <text x="16" y="24" class="kpiLabel">Toplam Push / Katkı</text>
    <text x="16" y="58" class="kpiValue" fill="#38BDF8">{stats["all_time_total"]:,}</text>
    <text x="16" y="80" class="kpiHint">{stats["restricted"]:,} Özel + {stats["public_and_repo"]:,} Açık / Repo</text>

    <rect x="214" y="0" width="198" height="96" rx="14" fill="url(#cardBg)" stroke="#8B5CF6" stroke-opacity="0.45"/>
    <text x="230" y="24" class="kpiLabel">Toplam Repo Erişimi</text>
    <text x="230" y="58" class="kpiValue" fill="#C4B5FD">{stats["total_repos"]}</text>
    <text x="230" y="80" class="kpiHint">{stats["public_repos"]} Halka Açık • {stats["private_repos"]} Özel</text>

    <rect x="428" y="0" width="198" height="96" rx="14" fill="url(#cardBg)" stroke="#10B981" stroke-opacity="0.45"/>
    <text x="444" y="24" class="kpiLabel">En Uzun / Aktif Seri</text>
    <text x="444" y="58" class="kpiValue" fill="#34D399">{stats["max_streak"]} Gün</text>
    <text x="444" y="80" class="kpiHint">Güncel: {stats["cur_streak"]} Gün • {stats["active_days"]} Aktif Gün</text>

    <rect x="642" y="0" width="198" height="96" rx="14" fill="url(#cardBg)" stroke="#EC4899" stroke-opacity="0.45"/>
    <text x="658" y="24" class="kpiLabel">Zirve Ay &amp; Gün Rekoru</text>
    <text x="658" y="58" class="kpiValue" fill="#F472B6">{stats["peak_month_val"]}</text>
    <text x="658" y="80" class="kpiHint">{stats["peak_month_name"]} {stats["year"]} • Günlük Max: {stats["max_day_val"]}</text>
  </g>

  <rect x="30" y="190" width="526" height="268" rx="16" fill="url(#cardBg)" stroke="#1E293B"/>
  <text x="50" y="218" class="secTitle">{stats["year"]} Aylık Push / Katkı Dağılımı</text>
  <text x="430" y="218" class="axisLabel" fill="#38BDF8">Toplam: {stats["year_total"]:,}</text>

  <g stroke="#1E293B" stroke-dasharray="4 4" stroke-width="1">
    <line x1="56" y1="250" x2="536" y2="250"/>
    <line x1="56" y1="295" x2="536" y2="295"/>
    <line x1="56" y1="340" x2="536" y2="340"/>
    <line x1="56" y1="385" x2="536" y2="385"/>
    <line x1="56" y1="422" x2="536" y2="422" stroke-dasharray="0" stroke="#334155"/>
  </g>

  <g>
{chr(10).join(bars_svg)}
  </g>

  <rect x="572" y="190" width="298" height="268" rx="16" fill="url(#cardBg)" stroke="#1E293B"/>
  <text x="592" y="218" class="secTitle">Repo Teknoloji Dağılımı</text>

  <g transform="translate(592, 240)">
    <text x="0" y="12" class="langName">TypeScript</text>
    <text x="256" y="12" text-anchor="end" class="langCount">{ts_c} repo</text>
    <rect x="0" y="19" width="256" height="8" rx="4" fill="#1E293B"/>
    <rect class="progAnim" x="0" y="19" width="{lang_width(ts_c)}" height="8" rx="4" fill="#3178C6"/>

    <text x="0" y="48" class="langName">Java (Android)</text>
    <text x="256" y="48" text-anchor="end" class="langCount">{java_c} repo</text>
    <rect x="0" y="55" width="256" height="8" rx="4" fill="#1E293B"/>
    <rect class="progAnim" x="0" y="55" width="{lang_width(java_c)}" height="8" rx="4" fill="#F59E0B"/>

    <text x="0" y="84" class="langName">JavaScript</text>
    <text x="256" y="84" text-anchor="end" class="langCount">{js_c} repo</text>
    <rect x="0" y="91" width="256" height="8" rx="4" fill="#1E293B"/>
    <rect class="progAnim" x="0" y="91" width="{lang_width(js_c)}" height="8" rx="4" fill="#FACC15"/>

    <text x="0" y="120" class="langName">Python (AI &amp; Bot)</text>
    <text x="256" y="120" text-anchor="end" class="langCount">{py_c} repo</text>
    <rect x="0" y="127" width="256" height="8" rx="4" fill="#1E293B"/>
    <rect class="progAnim" x="0" y="127" width="{lang_width(py_c)}" height="8" rx="4" fill="#10B981"/>

    <text x="0" y="156" class="langName">Kotlin (Compose / IDE)</text>
    <text x="256" y="156" text-anchor="end" class="langCount">{kt_c} repo</text>
    <rect x="0" y="163" width="256" height="8" rx="4" fill="#1E293B"/>
    <rect class="progAnim" x="0" y="163" width="{lang_width(kt_c)}" height="8" rx="4" fill="#8B5CF6"/>

    <text x="0" y="192" class="langName">C# / HTML / Diğer</text>
    <text x="256" y="192" text-anchor="end" class="langCount">{other_c} repo</text>
    <rect x="0" y="199" width="256" height="8" rx="4" fill="#1E293B"/>
    <rect class="progAnim" x="0" y="199" width="{lang_width(other_c)}" height="8" rx="4" fill="#EC4899"/>
  </g>

  <text x="30" y="480" class="footerTxt">Yıllık Geçmiş: {stats["year_history"]}  |  Son Güncelleme: {stats["updated_label"]}</text>
  <text x="870" y="480" text-anchor="end" class="footerTxt">GitHub GraphQL + Actions</text>
</svg>
"""


def update_readme_table(stats: dict) -> None:
    if not README_PATH.exists():
        return
    text = README_PATH.read_text(encoding="utf-8")
    monthly = stats["monthly"]
    rows = "\n".join(
        f"| **{MONTH_NAMES_TR[mm]} {stats['year']}** | `{monthly[mm]}` | {'🔥 Zirve Ay' if monthly[mm] == stats['peak_month_val'] and monthly[mm] > 0 else ('🟢 Aktif' if monthly[mm] > 0 else '⚪ -')} |"
        for mm in [f"{m:02d}" for m in range(1, 13)]
        if monthly[mm] > 0
    )
    block = (
        f"<!-- STATS:START -->\n"
        f"> **Tüm Zamanlar Toplam Katkı / Push:** `{stats['all_time_total']:,}` "
        f"(Yıllar: `{stats['year_history']}`) • **En Uzun Seri:** `{stats['max_streak']} gün` • "
        f"**Güncel Seri:** `{stats['cur_streak']} gün` • **Son Güncelleme:** `{stats['updated_label']}`\n\n"
        f"| Ay | Push / Katkı | Durum |\n"
        f"| :--- | :---: | :---: |\n"
        f"{rows}\n"
        f"<!-- STATS:END -->"
    )
    new_text = re.sub(r"<!-- STATS:START -->.*?<!-- STATS:END -->", block, text, flags=re.S)
    README_PATH.write_text(new_text, encoding="utf-8")


def main() -> None:
    token = os.environ.get("PROFILE_GH_TOKEN") or os.environ.get("GITHUB_TOKEN")
    if not token:
        raise SystemExit("No GitHub token provided.")
    stats = compute_stats(token)
    SVG_PATH.write_text(render_svg(stats), encoding="utf-8")
    update_readme_table(stats)


if __name__ == "__main__":
    main()
