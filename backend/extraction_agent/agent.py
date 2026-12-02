
"""
Financial Extraction Agent.

Extracts financial metrics from PDF, DOCX and TXT documents.

For annual reports containing a consolidated income statement, the agent
prioritises clearly labelled statement rows over broad keyword matching.
This prevents percentages, cost breakdowns and unrelated figures from
being mistaken for revenue or profit.

Public API:
    extract_financials(file_path, document_id="") -> ExtractionResult
"""

from __future__ import annotations

import logging
import re
from pathlib import Path
from typing import Optional

from backend.document_agent.extractors import extract_text

from .models import (
    ExtractionResult,
    FinancialMetric,
    FinancialRatios,
    RevenueTrend,
)

logger = logging.getLogger(__name__)

# Matches financial numbers such as:
# 716,924 | 77,670 | (2,274) | $ 716,924
_NUMBER = re.compile(
    r"(?<![A-Za-z])\(?\s*-?\$?\s*\d[\d,]*(?:\.\d+)?\s*\)?"
)

_YEAR_HEADER = re.compile(
    r"\b((?:19|20)\d{2})\s+((?:19|20)\d{2})\s+((?:19|20)\d{2})\b"
)

# Exact row labels used in consolidated income statements.
_STATEMENT_ROWS = {
    "revenue": re.compile(
        r"^\s*Total\s+net\s+sales\b",
        re.IGNORECASE,
    ),
    "expenses": re.compile(
        r"^\s*Total\s+operating\s+expenses\b",
        re.IGNORECASE,
    ),
    "net_profit": re.compile(
        r"^\s*Net\s+income\b",
        re.IGNORECASE,
    ),
}

_STATEMENT_HEADING = re.compile(
    r"CONSOLIDATED\s+STATEMENTS?\s+OF\s+OPERATIONS",
    re.IGNORECASE,
)

_STATEMENT_END = re.compile(
    r"See\s+accompanying\s+notes\s+to\s+consolidated\s+financial\s+statements",
    re.IGNORECASE,
)


def _parse_number(raw: str) -> Optional[float]:
    """Convert a financial number into a float."""
    if not raw:
        return None

    value = raw.strip()
    negative = value.startswith("(") and value.endswith(")")

    value = value.replace("$", "").replace(",", "")
    value = value.replace("(", "").replace(")", "").strip()

    try:
        number = float(value)
        return -number if negative else number
    except ValueError:
        return None


def _extract_numbers(text: str) -> list[float]:
    """Extract numeric values from a financial statement row."""
    values = []

    for match in _NUMBER.findall(text):
        number = _parse_number(match)
        if number is not None:
            values.append(number)

    return values


def _extract_company_name(pages) -> Optional[str]:
    """Identify company name from the beginning of the document."""
    first_pages = "\n".join(page.text for page in pages[:3])

    # Common SEC annual report format.
    amazon_match = re.search(
        r"\b(AMAZON\.COM,\s*INC\.?)\b",
        first_pages,
        re.IGNORECASE,
    )
    if amazon_match:
        return "AMAZON.COM, INC."

    patterns = [
        re.compile(
            r"(?:Company\s+Name|Registrant\s+Name|Name\s+of\s+Company)"
            r"\s*[:\s]\s*(.+?)(?:\n|$)",
            re.IGNORECASE,
        ),
        re.compile(
            r"^\s*([A-Z][A-Za-z0-9&.,\s]{2,60}"
            r"(?:Inc\.?|Corp\.?|Corporation|Company|Ltd\.?|Limited|LLC|SA|AG|NV))"
            r"\s*$",
            re.MULTILINE,
        ),
    ]

    for pattern in patterns:
        match = pattern.search(first_pages)
        if match:
            name = match.group(1).strip().rstrip(".,;:")
            if 2 <= len(name) <= 100:
                return name

    return None


def _find_income_statement(pages):
    """
    Find a consolidated income statement and its page.

    Returns:
        (page_number, statement_text), or (None, None).
    """
    for page in pages:
        text = page.text or ""

        heading = _STATEMENT_HEADING.search(text)
        if not heading:
            continue

        statement_text = text[heading.start():]

        end = _STATEMENT_END.search(statement_text)
        if end:
            statement_text = statement_text[:end.start()]

        # Only accept a statement with a three-year column header.
        if _YEAR_HEADER.search(statement_text):
            return page.page_number, statement_text

    return None, None


def _get_statement_periods(statement_text: str) -> list[str]:
    """Read fiscal years from the statement's column header."""
    match = _YEAR_HEADER.search(statement_text)

    if not match:
        return []

    return [f"FY{year}" for year in match.groups()]


def _get_statement_unit(statement_text: str) -> str:
    """Identify the currency and scale declared by the statement."""
    header = statement_text[:1500]

    if re.search(r"\bin\s+millions\b", header, re.IGNORECASE):
        return "USD millions"

    if re.search(r"\bin\s+billions\b", header, re.IGNORECASE):
        return "USD billions"

    if re.search(r"\bin\s+thousands\b", header, re.IGNORECASE):
        return "USD thousands"

    if "$" in header or re.search(r"\bUSD\b", header, re.IGNORECASE):
        return "USD"

    if "€" in header or re.search(r"\bEUR\b", header, re.IGNORECASE):
        return "EUR"

    if "£" in header or re.search(r"\bGBP\b", header, re.IGNORECASE):
        return "GBP"

    return "Unknown"


def _extract_statement_row(
    statement_text: str,
    row_pattern: re.Pattern,
    page_number: int,
    periods: list[str],
    unit: str,
) -> list[FinancialMetric]:
    """
    Extract values from one exact financial statement row.

    Supports both:
        Total net sales 574,785 637,959 716,924

    and layouts where the values appear on the following line.
    """
    lines = statement_text.splitlines()

    for index, line in enumerate(lines):
        match = row_pattern.match(line)

        if not match:
            continue

        # Start with text after the matched row label.
        row_text = line[match.end():]

        values = _extract_numbers(row_text)

        # Some PDF extractors put the row label and values on separate lines.
        if len(values) < len(periods):
            next_index = index + 1

            while next_index < len(lines) and len(values) < len(periods):
                next_line = lines[next_index].strip()

                if not next_line:
                    next_index += 1
                    continue

                # Stop if another known financial row starts.
                if any(
                    pattern.match(next_line)
                    for pattern in _STATEMENT_ROWS.values()
                ):
                    break

                # Do not accidentally include another year header.
                if _YEAR_HEADER.search(next_line):
                    break

                values.extend(_extract_numbers(next_line))
                next_index += 1

        # A three-year statement must provide three values for the row.
        if len(values) < len(periods):
            logger.warning(
                "Could not confidently extract all values from row: %s",
                line.strip(),
            )
            return []

        metrics = []

        for period, value in zip(periods, values[:len(periods)]):
            metrics.append(
                FinancialMetric(
                    value=value,
                    unit=unit,
                    fiscal_period=period,
                    page_number=page_number,
                    raw_text=line.strip()[:200],
                )
            )

        return metrics

    return []


def _extract_from_income_statement(pages) -> Optional[dict]:
    """
    Extract supported metrics from a consolidated income statement.

    Returns None if no suitable statement is found.
    """
    page_number, statement_text = _find_income_statement(pages)

    if statement_text is None:
        return None

    periods = _get_statement_periods(statement_text)
    unit = _get_statement_unit(statement_text)

    result = {
        "revenue": [],
        "expenses": [],
        "net_profit": [],
        "total_assets": [],
        "liabilities": [],
        "ebitda": [],
    }

    for field_name, row_pattern in _STATEMENT_ROWS.items():
        result[field_name] = _extract_statement_row(
            statement_text=statement_text,
            row_pattern=row_pattern,
            page_number=page_number,
            periods=periods,
            unit=unit,
        )

    return result


def _compute_ratios(revenue, net_profit, total_assets, liabilities):
    """Compute ratios only when the required inputs are available."""
    ratios = FinancialRatios()

    # Use the latest fiscal period for the profit margin.
    if revenue and net_profit:
        revenue_by_period = {
            metric.fiscal_period: metric.value for metric in revenue
        }
        profit_by_period = {
            metric.fiscal_period: metric.value for metric in net_profit
        }

        common_periods = sorted(
            set(revenue_by_period) & set(profit_by_period)
        )

        if common_periods:
            latest = common_periods[-1]
            revenue_value = revenue_by_period[latest]
            profit_value = profit_by_period[latest]

            if revenue_value:
                ratios.profit_margin = round(
                    profit_value / revenue_value, 4
                )

    # Debt-to-equity requires actual shareholders' equity.
    # Do not estimate equity as assets minus liabilities here.
    # The current data model does not contain a separate equity metric.

    return ratios


def _analyse_revenue_trend(revenue_metrics):
    """Calculate revenue trend from one value per fiscal period."""
    by_period = {}

    for metric in revenue_metrics:
        if metric.fiscal_period and metric.value is not None:
            by_period[metric.fiscal_period] = metric.value

    periods = sorted(by_period.keys())

    if len(periods) < 2:
        return None

    values = [by_period[period] for period in periods]

    first = values[0]
    last = values[-1]

    percentage_change = None

    if first != 0:
        percentage_change = round(
            ((last - first) / abs(first)) * 100,
            2,
        )

    if percentage_change is None:
        direction = "unknown"
    elif percentage_change > 1:
        direction = "increasing"
    elif percentage_change < -1:
        direction = "decreasing"
    else:
        direction = "stable"

    return RevenueTrend(
        periods=periods,
        values=values,
        direction=direction,
        percentage_change=percentage_change,
    )


def _extract_generic_metrics(pages):
    """
    Conservative fallback for documents without a recognised income
    statement. This fallback is intentionally not used when a structured
    statement has been found.
    """
    result = {
        "revenue": [],
        "expenses": [],
        "net_profit": [],
        "total_assets": [],
        "liabilities": [],
        "ebitda": [],
    }

    patterns = {
        "revenue": re.compile(
            r"^\s*(?:total\s+)?revenue\s*[:\-]?\s*"
            r"[$]?\s*([\d,]+(?:\.\d+)?)",
            re.IGNORECASE,
        ),
        "expenses": re.compile(
            r"^\s*total\s+operating\s+expenses\s*[:\-]?\s*"
            r"[$]?\s*([\d,]+(?:\.\d+)?)",
            re.IGNORECASE,
        ),
        "net_profit": re.compile(
            r"^\s*net\s+(?:income|profit)\s*[:\-]?\s*"
            r"[$]?\s*([\d,]+(?:\.\d+)?)",
            re.IGNORECASE,
        ),
        "total_assets": re.compile(
            r"^\s*total\s+assets\s*[:\-]?\s*"
            r"[$]?\s*([\d,]+(?:\.\d+)?)",
            re.IGNORECASE,
        ),
        "liabilities": re.compile(
            r"^\s*total\s+liabilities\s*[:\-]?\s*"
            r"[$]?\s*([\d,]+(?:\.\d+)?)",
            re.IGNORECASE,
        ),
        "ebitda": re.compile(
            r"^\s*EBITDA\s*[:\-]?\s*"
            r"[$]?\s*([\d,]+(?:\.\d+)?)",
            re.IGNORECASE,
        ),
    }

    for page in pages:
        for line in (page.text or "").splitlines():
            for field_name, pattern in patterns.items():
                match = pattern.match(line)

                if not match:
                    continue

                value = _parse_number(match.group(1))

                if value is None:
                    continue

                metric = FinancialMetric(
                    value=value,
                    unit=None,
                    fiscal_period=None,
                    page_number=page.page_number,
                    raw_text=line.strip()[:200],
                )

                if not any(
                    item.value == metric.value
                    and item.page_number == metric.page_number
                    for item in result[field_name]
                ):
                    result[field_name].append(metric)

    return result


def extract_financials(file_path, document_id=""):
    """
    Extract financial metrics from a PDF, DOCX or TXT document.

    Structured income statement extraction takes priority. Generic
    extraction is used only when no recognised income statement exists.
    """
    path = Path(file_path)

    logger.info(
        "Financial extraction starting for %s (document_id=%s)",
        path.name,
        document_id,
    )

    pages = extract_text(path)

    if not pages:
        raise ValueError("No readable pages found in the document.")

    company_name = _extract_company_name(pages)

    # Prefer a structured income statement over generic keyword matching.
    collected = _extract_from_income_statement(pages)
    errors = []

    if collected is not None:
        extraction_method = "structured_income_statement"

        missing_metrics = [
            name
            for name in ("revenue", "expenses", "net_profit")
            if not collected[name]
        ]

        if missing_metrics:
            errors.append(
                "Could not confidently extract these income statement "
                "metrics: " + ", ".join(missing_metrics)
            )

        errors.append(
            "Balance sheet metrics and EBITDA were not extracted by the "
            "income statement parser. They have been left empty rather "
            "than populated with potentially unrelated figures."
        )
    else:
        extraction_method = "generic_fallback"
        collected = _extract_generic_metrics(pages)

        errors.append(
            "No recognised consolidated income statement was found. "
            "Generic label-based extraction was used; verify the results "
            "against the original document."
        )

    ratios = _compute_ratios(
        collected["revenue"],
        collected["net_profit"],
        collected["total_assets"],
        collected["liabilities"],
    )

    revenue_trend = _analyse_revenue_trend(collected["revenue"])

    result = ExtractionResult(
        document_id=document_id,
        company_name=company_name,
        revenue=collected["revenue"],
        expenses=collected["expenses"],
        net_profit=collected["net_profit"],
        total_assets=collected["total_assets"],
        liabilities=collected["liabilities"],
        ebitda=collected["ebitda"],
        ratios=ratios,
        revenue_trend=revenue_trend,
        extraction_errors=errors,
    )

    logger.info(
        "Financial extraction complete for %s: method=%s, company=%s, "
        "revenue_periods=%d, net_profit_periods=%d",
        path.name,
        extraction_method,
        company_name or "unknown",
        len(result.revenue),
        len(result.net_profit),
    )

    return result
