from __future__ import annotations

import json
import re
from typing import ClassVar

from app.agent.contracts import AnalyzeTurnData
from app.schemas import (
    Draft,
    DraftVerification,
    Question,
    QuestionSlot,
    StoryCard,
    UserProfile,
    VerificationStatus,
)


class MockAgentGateway:
    """Deterministic Agent implementation for local development and demos."""

    _questions: ClassVar[dict[QuestionSlot, str]] = {
        QuestionSlot.EVENT: "请讲一段您想记录的经历。",
        QuestionSlot.SCENE: "这件事发生在什么时候、什么地方？",
        QuestionSlot.ACTION: "在这段经历里，您当时具体做了什么？",
        QuestionSlot.RESULT: "这件事后来带来了什么结果或变化？",
        QuestionSlot.FEELING: "回想这段经历，您现在有什么感受？",
    }
    _slot_priority = (
        QuestionSlot.EVENT,
        QuestionSlot.SCENE,
        QuestionSlot.ACTION,
        QuestionSlot.RESULT,
        QuestionSlot.FEELING,
    )
    _scene_pattern = re.compile(
        r"(去年|今年|那天|当天|早上|上午|中午|下午|晚上|退休后|\d{1,4}年|"
        r"\d{1,2}月|\d{1,2}日|在.{0,12}(家|社区|医院|学校|公园|车站|公司|店|村|路))"
    )
    _action_pattern = re.compile(
        r"(我|我们).{0,12}(开始|决定|跟着|反复|每天|主动|拿起|联系|照顾|坚持|"
        r"尝试|报名了|练习|准备|帮助|学习|做了|问了|说了)"
    )
    _result_pattern = re.compile(
        r"(后来|最后|结果|从此|因此|于是|现在|终于|成功|顺利|认识了|学会了|"
        r"变得|带来了|报名参加了下一次)"
    )
    _feeling_pattern = re.compile(
        r"(觉得|感到|开心|高兴|紧张|感动|自豪|安心|遗憾|难过|害怕|幸福|满足|"
        r"有信心|更有自信)"
    )
    _sensitive_pattern = re.compile(r"(身份证|住址|手机号|电话是|1[3-9]\d{9}|\d{17}[\dXx])")

    def story_completed(self, conversation_id: str) -> None:
        """Local mock runs do not consume Dify tokens."""

    async def opening_question(
        self, *, conversation_id: str, profile: UserProfile | None = None
    ) -> Question:
        del conversation_id
        text = "您好，今天想跟我聊点什么？最近的一件小事，或是一直记在心里的往事，都可以慢慢讲。"
        if profile and profile.hobbies:
            text = f"您好，今天想聊聊“{profile.hobbies[0]}”吗？也可以聊点别的，您慢慢讲。"
        return Question(slot=QuestionSlot.EVENT, text=text)

    async def analyze_turn(
        self,
        answers: list[str],
        *,
        answer_slots: list[str],
        conversation_id: str,
        profile: UserProfile | None = None,
        context: dict[str, object] | None = None,
    ) -> AnalyzeTurnData:
        del conversation_id, profile
        normalized = [answer.strip() for answer in answers if answer.strip()]
        normalized_slots = [QuestionSlot(slot) for slot in answer_slots]
        if len(normalized) != len(normalized_slots):
            raise ValueError("answers and answer_slots must have the same length")

        by_slot: dict[QuestionSlot, list[str]] = {}
        for slot, answer in zip(normalized_slots, normalized, strict=True):
            by_slot.setdefault(slot, []).append(answer)

        event = self._first_for_slot(by_slot, QuestionSlot.EVENT)
        if event is None and normalized:
            event = normalized[0]
        scene = self._first_for_slot(by_slot, QuestionSlot.SCENE)
        if scene and event and scene not in event:
            event = f"{event.rstrip('。！？!? ')}。{scene}"

        joined = "\n".join(normalized)
        action = self._first_for_slot(by_slot, QuestionSlot.ACTION)
        result = self._first_for_slot(by_slot, QuestionSlot.RESULT)
        feeling = self._first_for_slot(by_slot, QuestionSlot.FEELING)
        action = action or self._matching_answer(normalized, self._action_pattern)
        result = result or self._matching_answer(normalized, self._result_pattern)
        feeling = feeling or self._matching_answer(normalized, self._feeling_pattern)

        missing_slots: list[QuestionSlot] = []
        if not normalized:
            missing_slots.append(QuestionSlot.EVENT)
        if scene is None and not self._scene_pattern.search(joined):
            missing_slots.append(QuestionSlot.SCENE)
        if action is None:
            missing_slots.append(QuestionSlot.ACTION)
        if result is None:
            missing_slots.append(QuestionSlot.RESULT)
        if feeling is None:
            missing_slots.append(QuestionSlot.FEELING)

        previous = None
        if context and context.get("current_story_card_json"):
            previous = StoryCard.model_validate_json(str(context["current_story_card_json"]))
            history = json.loads(str(context["conversation_history_json"]))
            last = history[-1]
            event = previous.event
            if (
                context.get("intent") == "turn"
                and last["role"] == "user"
                and last["content"] != "这题先跳过。"
            ):
                event = (event + " " + last["content"])[-1000:]
            action, result, feeling = previous.action, previous.result, previous.feeling
        facts = StoryCard(
            title=previous.title if previous else self._make_title(event or "（待补充具体经历）"),
            event=event or "（待补充具体经历）",
            action=action,
            result=result,
            feeling=feeling,
        )
        estimated_chars = self._estimate_draft_chars(facts)
        ready_by_material = (
            not facts.event.startswith("（待补充")
            and estimated_chars >= 500
            and sum(bool(value) for value in (facts.action, facts.result, facts.feeling)) >= 2
        )
        reply = None
        ready = ready_by_material
        if previous and not ready_by_material:
            asked = {item["content"] for item in history if item["role"] == "assistant"}
            prompts = [
                "刚加入舞蹈队时，有没有哪个动作让您印象特别深？"
                if "舞蹈" in event
                else "当时身边还有谁？",
                "那天有没有人对您说过一句至今还记得的话？",
                "您还记得当时周围的声音或景色吗？",
                "后来发生了什么让您意想不到的事？",
                "现在回想起来，您最想留住什么？",
            ]
            reply = next((q for q in prompts if q not in asked), None)
        elif ready_by_material:
            reply = "目前的素材已经足够整理成一篇完整故事。"
        return AnalyzeTurnData(
            facts=facts,
            ready_to_generate=ready,
            estimated_draft_chars=estimated_chars,
            reply=reply,
            missing_slots=missing_slots,
            safety_flag="review" if self._sensitive_pattern.search(joined) else "safe",
        )

    async def follow_up_question(
        self,
        follow_up_index: int,
        *,
        answers: list[str],
        answer_slots: list[str],
        analysis: AnalyzeTurnData,
        context: dict[str, object] | None = None,
        conversation_id: str,
        profile: UserProfile | None = None,
    ) -> Question:
        del answers, answer_slots, profile, conversation_id
        if follow_up_index < 0:
            raise ValueError("follow_up_index is outside the allowed range")
        if not analysis.missing_slots:
            raise ValueError("cannot compose a follow-up without a missing slot")
        slot = min(
            analysis.missing_slots,
            key=self._slot_priority.index,
        )
        return Question(slot=slot, text=self._questions[slot])

    async def organize_story(self, answers: list[str], *, conversation_id: str) -> StoryCard:
        fallback_slots = [
            QuestionSlot.EVENT,
            QuestionSlot.ACTION,
            QuestionSlot.RESULT,
            QuestionSlot.FEELING,
        ][: len(answers)]
        analysis = await self.analyze_turn(
            answers,
            answer_slots=[slot.value for slot in fallback_slots],
            profile=None,
            conversation_id=conversation_id,
        )
        return analysis.facts

    async def verify_draft(
        self,
        story_card: StoryCard,
        content: str,
        *,
        conversation_id: str,
        context: dict[str, object] | None = None,
    ) -> Draft:
        return Draft(content=content, verification=DraftVerification(status=VerificationStatus.PASSED))

    async def write_draft(
        self,
        story_card: StoryCard,
        *,
        conversation_id: str,
        context: dict[str, object] | None = None,
    ) -> Draft:
        del conversation_id
        facts = (
            story_card.time, story_card.place, story_card.people, story_card.event,
            story_card.action,
            story_card.result,
            story_card.feeling,
        )
        source = "".join(self._as_sentence(fact) for fact in facts if fact)
        # The local mock cannot expand prose intelligently, but it should still
        # exercise the same 500–800 character product contract as a real model.
        if not source:
            source = "用户还没有提供可用于整理的故事素材。"
        paragraphs: list[str] = []
        while sum(len(part) for part in paragraphs) < 520:
            paragraphs.append(source)
        content = "\n\n".join(paragraphs)[:800]
        return Draft(
            content=content,
            verification=DraftVerification(status=VerificationStatus.PASSED, issues=[]),
        )

    @staticmethod
    def _first_for_slot(by_slot: dict[QuestionSlot, list[str]], slot: QuestionSlot) -> str | None:
        values = by_slot.get(slot)
        return values[0] if values else None

    @staticmethod
    def _matching_answer(answers: list[str], pattern: re.Pattern[str]) -> str | None:
        return next((answer for answer in answers if pattern.search(answer)), None)

    @staticmethod
    def _make_title(event: str) -> str:
        compact = event.strip("。！？!? ")
        if event.startswith("（待补充"):
            return "待完善的故事"
        return compact[:18] or "我的拾光故事"

    @staticmethod
    def _estimate_draft_chars(story_card: StoryCard) -> int:
        facts = (story_card.time, story_card.place, story_card.people, story_card.event, story_card.action, story_card.result, story_card.feeling)
        supported_chars = sum(
            sum(not character.isspace() for character in (fact or "")) for fact in facts
        )
        filled_fields = sum(bool(fact and fact.strip()) for fact in facts)
        return min(800, 100 + supported_chars * 3 + filled_fields * 110)

    @staticmethod
    def _as_sentence(text: str) -> str:
        stripped = text.strip()
        if not stripped:
            return ""
        return stripped if stripped.endswith(("。", "！", "？", ".", "!", "?")) else f"{stripped}。"
