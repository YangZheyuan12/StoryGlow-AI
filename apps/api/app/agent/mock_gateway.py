from __future__ import annotations

from app.agent.policies import MAX_FOLLOW_UP_QUESTIONS
from app.schemas import (
    Draft,
    DraftVerification,
    Question,
    QuestionSlot,
    StoryCard,
    VerificationStatus,
)


class MockAgentGateway:
    """Deterministic Agent implementation for local development and demos."""

    _follow_ups = (
        Question(slot=QuestionSlot.ACTION, text="在这段经历里，您当时做了什么？"),
        Question(slot=QuestionSlot.RESULT, text="这件事后来带来了什么结果或变化？"),
        Question(slot=QuestionSlot.FEELING, text="回想这段经历，您现在有什么感受？"),
    )

    async def opening_question(self, *, conversation_id: str) -> Question:
        del conversation_id
        return Question(slot=QuestionSlot.EVENT, text="请讲一段您想记录的经历。")

    async def follow_up_question(
        self,
        follow_up_index: int,
        *,
        answers: list[str],
        conversation_id: str,
    ) -> Question:
        del answers, conversation_id
        if not 0 <= follow_up_index < MAX_FOLLOW_UP_QUESTIONS:
            raise ValueError("follow_up_index is outside the allowed range")
        return self._follow_ups[follow_up_index].model_copy(deep=True)

    async def organize_story(
        self, answers: list[str], *, conversation_id: str
    ) -> StoryCard:
        del conversation_id
        normalized = [answer.strip() for answer in answers if answer.strip()]
        event = normalized[0] if normalized else "（待补充具体经历）"
        return StoryCard(
            title=self._make_title(event),
            event=event,
            action=self._answer_at(normalized, 1),
            result=self._answer_at(normalized, 2),
            feeling=self._answer_at(normalized, 3),
        )

    async def write_draft(
        self, story_card: StoryCard, *, conversation_id: str
    ) -> Draft:
        del conversation_id
        facts = (
            story_card.event,
            story_card.action,
            story_card.result,
            story_card.feeling,
        )
        content = "".join(self._as_sentence(fact) for fact in facts if fact)
        return Draft(
            content=content,
            verification=DraftVerification(status=VerificationStatus.PASSED, issues=[]),
        )

    @staticmethod
    def _answer_at(answers: list[str], index: int) -> str | None:
        return answers[index] if index < len(answers) else None

    @staticmethod
    def _make_title(event: str) -> str:
        compact = event.strip("。！？!? ")
        if event.startswith("（待补充"):
            return "待完善的故事"
        return compact[:18] or "我的拾光故事"

    @staticmethod
    def _as_sentence(text: str) -> str:
        stripped = text.strip()
        if not stripped:
            return ""
        return stripped if stripped.endswith(("。", "！", "？", ".", "!", "?")) else f"{stripped}。"
