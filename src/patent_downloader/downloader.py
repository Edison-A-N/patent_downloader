"""Main patent downloader implementation."""

import concurrent.futures
import logging
import os
import re
import threading
import time
from functools import wraps
from pathlib import Path
from typing import Callable, Dict, List, Optional

import requests
from bs4 import BeautifulSoup

from .file_utils import read_patent_numbers_from_file
from .exceptions import (
    PatentDownloadError,
    PatentNotFoundError,
    DownloadFailedError,
    NetworkError,
    InvalidPatentNumberError,
)
from .models import PatentInfo

logger = logging.getLogger(__name__)


def retry_on_network_error(max_retries: int = 3, backoff_factor: float = 1.0):
    """
    Decorator to retry functions on network-related errors.

    Args:
        max_retries: Maximum number of retry attempts
        backoff_factor: Factor to increase wait time between retries
    """

    def decorator(func):
        @wraps(func)
        def wrapper(self, *args, **kwargs):
            last_exception = None
            for attempt in range(max_retries):
                try:
                    return func(self, *args, **kwargs)
                except (requests.RequestException, NetworkError, DownloadFailedError) as e:
                    last_exception = e
                    if attempt < max_retries - 1:  # Don't log on last attempt
                        wait_time = backoff_factor * (2**attempt)  # Exponential backoff
                        error_msg = f"Attempt {attempt + 1} failed for {func.__name__}: {e}. Retrying in {wait_time:.1f} seconds..."

                        # Use standard logging system for automatic level filtering
                        # Only show retry info in verbose mode (level 2+)
                        if logging.getLogger().level <= logging.INFO:
                            logger.info(error_msg)

                        time.sleep(wait_time)
                    continue
                except Exception:
                    # Don't retry on non-network errors
                    raise

            # All retries exhausted
            error_msg = f"All {max_retries} attempts failed for {func.__name__}"

            # Use standard logging system for automatic level filtering
            # Change retry failure log level to WARNING instead of ERROR
            logger.warning(error_msg)

            raise last_exception

        return wrapper

    return decorator


class PatentDownloader:
    """Main class for downloading patents from Google Patents."""

    def __init__(self, timeout: int = 30, user_agent: Optional[str] = None, max_retries: int = 3, progress_logger=None):
        """
        Initialize the patent downloader.

        Args:
            timeout: Request timeout in seconds
            user_agent: Custom user agent string
            max_retries: Maximum number of retry attempts for failed requests (default: 3)
            progress_logger: Optional ProgressLogger instance for coordinated logging
        """
        self.timeout = timeout
        self.user_agent = user_agent or (
            "Mozilla/5.0 (Windows NT 10.0; Win64; x64) "
            "AppleWebKit/537.36 (KHTML, like Gecko) "
            "Chrome/91.0.4472.124 Safari/537.36"
        )
        self.max_retries = max_retries
        self.progress_logger = progress_logger
        self.session = requests.Session()
        self.session.headers.update(
            {
                "User-Agent": self.user_agent,
                "Accept": "application/pdf,application/octet-stream,*/*",
                "Accept-Language": "en-US,en;q=0.9",
            }
        )

    @retry_on_network_error(max_retries=3)
    def download_patent_data(self, patent_number: str) -> bytes:
        """
        Download a patent PDF from Google Patents and return the data as bytes.
        """
        try:
            self._validate_patent_number(patent_number)
            patent_page = self._fetch_patent_page(patent_number)
            pdf_link = self._retrieve_pdf_link(patent_number, patent_page)
            return self._download_pdf_data(pdf_link, patent_number, patent_page.url)
        except Exception as e:
            raise DownloadFailedError(f"Error downloading patent {patent_number}: {e}") from e

    @retry_on_network_error(max_retries=3)
    def download_patent(self, patent_number: str, output_dir: str = ".") -> bool:
        """
        Download a patent PDF from Google Patents.

        Args:
            patent_number: The patent number to download (e.g., "WO2013078254A1")
            output_dir: Directory to save the PDF file (default: current directory)

        Returns:
            bool: True if download successful, False otherwise

        Raises:
            InvalidPatentNumberError: If patent number is invalid
            PatentNotFoundError: If patent is not found
            DownloadFailedError: If download fails
            NetworkError: If there's a network error
        """
        try:
            self._validate_patent_number(patent_number)
            patent_page = self._fetch_patent_page(patent_number)

            # Expand ~ to home directory
            output_path = Path(os.path.expanduser(output_dir))
            output_path.mkdir(parents=True, exist_ok=True)

            pdf_link = self._retrieve_pdf_link(patent_number, patent_page)

            if not pdf_link:
                raise PatentNotFoundError(f"Could not find PDF download link for patent {patent_number}")

            # Download the PDF
            return self._download_pdf(pdf_link, patent_number, output_path, patent_page.url)

        except requests.RequestException as e:
            raise NetworkError(f"Network error: {e}") from e
        except PatentDownloadError:
            raise
        except Exception as e:
            raise DownloadFailedError(f"Unexpected error: {e}") from e

    def download_patents(
        self,
        patent_numbers: List[str],
        output_dir: str = ".",
        progress_callback: Optional[Callable[[int, int, str, bool], None]] = None,
    ) -> Dict[str, bool]:
        """
        Download multiple patents using thread-based concurrency.

        Args:
            patent_numbers: List of patent numbers to download
            output_dir: Directory to save the PDF files
            progress_callback: Callback function for progress updates
                Signature: (completed: int, total: int, patent_number: str, success: bool) -> None

        Returns:
            Dict mapping patent numbers to success status
        """
        results = {}
        results_lock = threading.Lock()
        max_workers = 4  # Fixed number of workers
        completed = 0
        total = len(patent_numbers)

        def download_single_patent(patent_number: str) -> None:
            """Download a single patent and store result with thread safety."""
            nonlocal completed
            try:
                success = self.download_patent(patent_number, output_dir)
                with results_lock:
                    results[patent_number] = success
                    completed += 1
                    if progress_callback:
                        progress_callback(completed, total, patent_number, success)
            except Exception:
                with results_lock:
                    results[patent_number] = False
                    completed += 1
                    if progress_callback:
                        progress_callback(completed, total, patent_number, False)

        # Use ThreadPoolExecutor for concurrent downloads
        with concurrent.futures.ThreadPoolExecutor(max_workers=max_workers) as executor:
            # Submit all download tasks
            futures = [executor.submit(download_single_patent, patent_number) for patent_number in patent_numbers]

            # Wait for all tasks to complete
            concurrent.futures.wait(futures)

        return results

    def download_patents_from_file(
        self,
        file_path: str,
        has_header: bool = False,
        output_dir: str = ".",
        progress_callback: Optional[Callable[[int, int, str, bool], None]] = None,
    ) -> Dict[str, bool]:
        """
        Download patents from a file (txt or csv).

        Args:
            file_path: Path to the file containing patent numbers
            has_header: Whether the file has a header row
            output_dir: Directory to save the PDF files
            progress_callback: Callback function for progress updates
                Signature: (completed: int, total: int, patent_number: str, success: bool) -> None

        Returns:
            Dict mapping patent numbers to success status

        Raises:
            FileNotFoundError: If file does not exist
            ValueError: If file format is invalid or contains no patent numbers
        """

        try:
            patent_numbers = read_patent_numbers_from_file(file_path, has_header)
            return self.download_patents(patent_numbers, output_dir, progress_callback)

        except FileNotFoundError:
            raise
        except ValueError:
            raise
        except Exception as e:
            raise DownloadFailedError(f"Failed to read patent numbers from file: {e}") from e

    @retry_on_network_error(max_retries=3)
    def get_patent_info(self, patent_number: str) -> PatentInfo:
        """
        Get information about a patent.

        Args:
            patent_number: The patent number

        Returns:
            PatentInfo object with patent details

        Raises:
            PatentNotFoundError: If patent is not found
        """
        try:
            self._validate_patent_number(patent_number)

            response = self._fetch_patent_page(patent_number)

            return self._parse_patent_info(response.content, patent_number, response.url)

        except requests.RequestException as e:
            raise NetworkError(f"Network error: {e}") from e
        except Exception as e:
            raise PatentNotFoundError(f"Could not retrieve patent info: {e}") from e

    def _validate_patent_number(self, patent_number: str) -> None:
        """Validate patent number format."""
        if not patent_number or not isinstance(patent_number, str):
            raise InvalidPatentNumberError("Patent number must be a non-empty string")

        # Basic validation - can be enhanced with more specific patterns
        if len(patent_number.strip()) < 3:
            raise InvalidPatentNumberError("Patent number too short")

    @retry_on_network_error(max_retries=3)
    def _fetch_patent_page(self, patent_number: str) -> requests.Response:
        """Fetch the best matching Google Patents page for a patent number."""
        attempted_urls: List[str] = []
        last_exception: Optional[requests.RequestException] = None

        for candidate in self._normalize_patent_candidates(patent_number):
            patent_url = f"https://patents.google.com/patent/{candidate}/en"
            attempted_urls.append(patent_url)

            try:
                response = self.session.get(patent_url, timeout=self.timeout, allow_redirects=True)
                if response.status_code == 404:
                    continue
                response.raise_for_status()
                return response
            except requests.RequestException as e:
                last_exception = e

        if last_exception:
            raise NetworkError(
                f"Failed to fetch Google Patents page for {patent_number}. Tried: {', '.join(attempted_urls)}"
            ) from last_exception

        raise PatentNotFoundError(
            f"Could not find Google Patents page for {patent_number}. Tried: {', '.join(attempted_urls)}"
        )

    @retry_on_network_error(max_retries=3)
    def _retrieve_pdf_link(self, patent_number: str, patent_page: requests.Response) -> str:
        """Probe candidate download URLs and return the first verified PDF endpoint."""
        try:
            candidate_urls = self._build_pdf_candidate_urls(patent_page, patent_number)
            for candidate_url in candidate_urls:
                verified_url = self._probe_pdf_url(candidate_url, patent_page.url)
                if verified_url:
                    return verified_url

            raise PatentNotFoundError(f"Could not find a verified PDF download link for patent {patent_number}")

        except requests.RequestException as e:
            raise NetworkError(f"Network error: {e}") from e
        except PatentDownloadError:
            raise
        except Exception as e:
            raise DownloadFailedError(f"Unexpected error: {e}") from e

    def _normalize_patent_candidates(self, patent_number: str) -> List[str]:
        """Generate likely publication identifiers used by Google Patents."""
        patent = patent_number.strip().upper()
        patent = patent.removeprefix("PATENT/")
        patent = re.sub(r"\s+", "", patent)

        candidates: List[str] = []
        for value in (patent, patent.removesuffix("/EN"), patent.removesuffix("/FR")):
            if value and value not in candidates:
                candidates.append(value)

        if re.fullmatch(r"[A-Z]{2}\d{6,}", patent):
            for suffix in ("A1", "A2", "B1", "B2"):
                value = patent + suffix
                if value not in candidates:
                    candidates.append(value)

        return candidates

    def _build_pdf_candidate_urls(self, patent_page: requests.Response, patent_number: str) -> List[str]:
        """Collect likely PDF endpoints from the patent page and known Google storage URLs."""
        soup = BeautifulSoup(patent_page.content, "html.parser")
        candidate_urls: List[str] = []

        for link in soup.find_all("a", href=True):
            href = requests.compat.urljoin(patent_page.url, link["href"])
            link_text = " ".join(link.get_text(" ", strip=True).split()).lower()
            href_lower = href.lower()

            if ".pdf" in href_lower or "download" in href_lower or "download" in link_text:
                self._append_candidate_url(candidate_urls, href)

        publication = self._extract_publication_from_response(patent_page) or patent_number.upper()
        publication_candidates = [publication, *self._normalize_patent_candidates(patent_number)]

        for publication_candidate in publication_candidates:
            self._append_candidate_url(
                candidate_urls,
                f"https://patentimages.storage.googleapis.com/pdfs/{publication_candidate}.pdf",
            )
            self._append_candidate_url(
                candidate_urls,
                f"https://patentimages.storage.googleapis.com/{publication_candidate}.pdf",
            )
            self._append_candidate_url(
                candidate_urls,
                f"https://patents.google.com/patent/{publication_candidate}/en/download",
            )
            self._append_candidate_url(
                candidate_urls,
                f"https://patents.google.com/xhr/query?url=patent={publication_candidate}&download=true",
            )

        return candidate_urls

    def _append_candidate_url(self, candidate_urls: List[str], url: str) -> None:
        """Append a candidate URL if it is non-empty and not already present."""
        if url and url not in candidate_urls:
            candidate_urls.append(url)

    def _extract_publication_from_response(self, patent_page: requests.Response) -> Optional[str]:
        """Extract the canonical publication number from a Google Patents page."""
        soup = BeautifulSoup(patent_page.content, "html.parser")
        canonical = soup.find("link", rel="canonical")
        canonical_url = canonical.get("href") if canonical else patent_page.url
        match = re.search(r"/patent/([^/]+)/", canonical_url)
        if match:
            return match.group(1).upper()
        return None

    def _is_pdf_response(self, response: requests.Response) -> bool:
        """Return True when a response looks like a real PDF."""
        content_type = response.headers.get("content-type", "").lower()
        return response.content.startswith(b"%PDF-") or "application/pdf" in content_type

    def _probe_pdf_url(self, url: str, referer: str) -> Optional[str]:
        """Probe a candidate URL and return the verified PDF URL if valid."""
        try:
            response = self.session.get(url, headers={"Referer": referer}, timeout=self.timeout, allow_redirects=True)
            response.raise_for_status()
        except requests.RequestException as e:
            logger.warning("Failed probing PDF candidate %s: %s", url, e)
            return None

        if self._is_pdf_response(response):
            return response.url

        content_type = response.headers.get("content-type", "")
        snippet = response.text[:120].strip().replace("\n", " ")
        logger.warning(
            "Rejected non-PDF response from %s (content-type=%s, snippet=%s)",
            response.url,
            content_type or "unknown",
            snippet,
        )
        return None

    @retry_on_network_error(max_retries=3)
    def _download_pdf_data(self, pdf_link: str, patent_number: str, referer: str) -> bytes:
        """Download the PDF data and return as bytes."""
        try:
            headers = {"Referer": referer}

            # Use ProgressLogger if available for download progress
            if self.progress_logger:
                self.progress_logger.log_message(f"Downloading PDF for patent {patent_number}...", "info")
            else:
                logger.info(f"Downloading PDF data for patent {patent_number} from {pdf_link}")

            pdf_response = self.session.get(pdf_link, headers=headers, timeout=self.timeout)
            pdf_response.raise_for_status()

            if not self._is_pdf_response(pdf_response):
                content_type = pdf_response.headers.get("content-type", "").lower()
                raise DownloadFailedError(
                    f"Refusing to save non-PDF response for patent {patent_number} "
                    f"(content-type: {content_type or 'unknown'})"
                )

            success_msg = (
                f"Successfully downloaded PDF data for patent {patent_number} ({len(pdf_response.content)} bytes)"
            )
            if self.progress_logger:
                self.progress_logger.log_message(success_msg, "info")
            else:
                logger.info(success_msg)
            return pdf_response.content

        except Exception as e:
            raise DownloadFailedError(f"Failed to download PDF data: {e}") from e

    def _download_pdf(self, pdf_link: str, patent_number: str, output_path: Path, referer: str) -> bool:
        """Download the PDF file."""
        try:
            pdf_data = self._download_pdf_data(pdf_link, patent_number, referer)

            output_file = output_path / f"{patent_number}.pdf"
            with open(output_file, "wb") as f:
                f.write(pdf_data)

            success_msg = f"Successfully downloaded {output_file}"
            if self.progress_logger:
                self.progress_logger.log_message(success_msg, "success")
            else:
                logger.info(success_msg)
            return True

        except Exception:
            return False

    def _parse_patent_info(self, content: bytes, patent_number: str, patent_url: str) -> PatentInfo:
        """Parse patent information from the HTML content."""
        soup = BeautifulSoup(content, "html.parser")

        # Extract basic information
        title = self._extract_title(soup)
        inventors = self._extract_inventors(soup)
        assignee = self._extract_assignee(soup)
        publication_date = self._extract_publication_date(soup)
        abstract = self._extract_abstract(soup)

        return PatentInfo(
            patent_number=patent_number,
            title=title,
            inventors=inventors,
            assignee=assignee,
            publication_date=publication_date,
            abstract=abstract,
            url=patent_url,
        )

    def _extract_title(self, soup: BeautifulSoup) -> str:
        """Extract patent title."""
        title_elem = soup.find("span", itemprop="title")
        if title_elem:
            return title_elem.get_text().strip()

        # Fallback to h1
        h1_elem = soup.find("h1")
        if h1_elem:
            return h1_elem.get_text().strip()

        return "Unknown Title"

    def _extract_inventors(self, soup: BeautifulSoup) -> List[str]:
        """Extract inventor names."""
        inventors = []
        inventor_elems = soup.find_all("span", itemprop="inventor")

        for elem in inventor_elems:
            name = elem.get_text().strip()
            if name:
                inventors.append(name)

        return inventors

    def _extract_assignee(self, soup: BeautifulSoup) -> str:
        """Extract assignee information."""
        assignee_elem = soup.find("span", itemprop="assignee")
        if assignee_elem:
            return assignee_elem.get_text().strip()

        return "Unknown Assignee"

    def _extract_publication_date(self, soup: BeautifulSoup) -> str:
        """Extract publication date."""
        date_elem = soup.find("time", itemprop="publicationDate")
        if date_elem:
            return date_elem.get_text().strip()

        return "Unknown Date"

    def _extract_abstract(self, soup: BeautifulSoup) -> str:
        """Extract patent abstract."""
        abstract_elem = soup.find("div", itemprop="abstract")
        if abstract_elem:
            return abstract_elem.get_text().strip()

        return "No abstract available"

    def __enter__(self):
        """Context manager entry."""
        return self

    def __exit__(self, exc_type, exc_val, exc_tb):
        """Context manager exit."""
        self.session.close()
