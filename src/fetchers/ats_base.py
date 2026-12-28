import abc
import asyncio
import logging
from typing import Any, Dict, List, Optional, Sequence, Tuple, Union

import httpx

from src.fetchers.base import BaseJobFetcher
from src.models.config_models import ATSBoardConfig, SearchProfile
from src.models.job import JobPosting

logger = logging.getLogger("job_hunter.fetchers.ats")

ATSBoardEntry = Union[str, ATSBoardConfig, Dict[str, Any]]


class BaseATSFetcher(BaseJobFetcher):
    """Базовый класс для прямых ATS-коннекторов с ограниченным параллелизмом по доскам."""

    is_full_board: bool = True
    ats_profile_attr: str = ""
    target_boards: Dict[str, Tuple[str, str]] = {}
    max_concurrency: int = 5

    def __init__(
        self,
        name: str,
        boards: Optional[Sequence[ATSBoardEntry]] = None,
        is_free: bool = True,
    ):
        super().__init__(name=name, is_free=is_free)
        self._boards: Optional[List[ATSBoardEntry]] = list(boards) if boards is not None else None

    @classmethod
    def _normalize_board(cls, entry: ATSBoardEntry) -> ATSBoardConfig:
        if isinstance(entry, ATSBoardConfig):
            board = entry.model_copy()
        elif isinstance(entry, dict):
            board = ATSBoardConfig(**entry)
        else:
            board = ATSBoardConfig(slug=str(entry).strip())
        board.slug = board.slug.strip()

        meta = cls.target_boards.get(board.slug.lower())
        if meta:
            if not board.name:
                board.name = meta[0]
            if not board.domain:
                board.domain = meta[1]
        return board

    @classmethod
    def _extract_slug(cls, entry: ATSBoardEntry) -> str:
        return cls._normalize_board(entry).slug

    @staticmethod
    def _format_company_name(slug: str) -> str:
        return slug.replace("-", " ").replace("_", " ").title()

    def _get_raw_boards(self, search_profile: SearchProfile) -> Sequence[ATSBoardEntry]:
        if self._boards is not None:
            return self._boards
        if self.ats_profile_attr:
            return getattr(search_profile.ats, self.ats_profile_attr, []) or []
        return []

    async def fetch(self, search_profile: SearchProfile) -> List[JobPosting]:
        raw_boards = self._get_raw_boards(search_profile)
        board_configs = [b for b in (self._normalize_board(entry) for entry in raw_boards) if b.slug]
        if not board_configs:
            logger.info(f"[{self.name}] Список досок пуст.")
            return []

        semaphore = asyncio.Semaphore(self.max_concurrency)

        async with self.get_client() as client:
            async def _bounded_fetch(board: ATSBoardConfig) -> List[JobPosting]:
                async with semaphore:
                    return await self._fetch_board(client, board, search_profile)

            results = await asyncio.gather(
                *(_bounded_fetch(b) for b in board_configs),
                return_exceptions=True,
            )

        jobs: List[JobPosting] = []
        for board, res in zip(board_configs, results, strict=True):
            if isinstance(res, list):
                jobs.extend(res)
            elif isinstance(res, Exception):
                logger.warning(f"[{self.name}] Ошибка получения вакансий для '{board.slug}': {res}")

        logger.info(f"[{self.name}] Собрано вакансий ({len(board_configs)} досок): {len(jobs)}")
        return jobs

    @abc.abstractmethod
    async def _fetch_board(
        self,
        client: httpx.AsyncClient,
        board: ATSBoardConfig,
        search_profile: SearchProfile,
    ) -> List[JobPosting]:
        """Загружает и парсит вакансии одной ATS-доски."""
        pass
