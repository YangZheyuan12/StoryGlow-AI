from __future__ import annotations

from uuid import uuid4

import pytest

from app.agent.contracts import AnalyzeTurnData
from app.agent.mock_gateway import MockAgentGateway
from app.schemas import (
    Draft,
    DraftVerification,
    ErrorCode,
    Question,
    UIState,
    UserProfile,
    VerificationStatus,
)
from app.services.conversation import ConversationService
from app.services.errors import DomainError
from app.services.repositories import InMemoryConversationRepository


class CountingAgent(MockAgentGateway):
    def __init__(self) -> None:
        self.analyze_calls = 0
        self.follow_up_calls = 0

    async def analyze_turn(
        self,
        answers: list[str],
        *,
        answer_slots: list[str],
        conversation_id: str,
        context=None,
        profile=None,
    ):
        self.analyze_calls += 1
        return await super().analyze_turn(
            answers,
            answer_slots=answer_slots,
            conversation_id=conversation_id,
            context=context,
            profile=profile,
        )

    async def follow_up_question(
        self,
        follow_up_index: int,
        *,
        answers: list[str],
        answer_slots: list[str],
        analysis,
        conversation_id: str,
        context=None,
        profile=None,
    ) -> Question:
        self.follow_up_calls += 1
        return await super().follow_up_question(
            follow_up_index,
            answers=answers,
            answer_slots=answer_slots,
            analysis=analysis,
            conversation_id=conversation_id,
            context=context,
            profile=profile,
        )


class ShortDraftAgent(MockAgentGateway):
    def __init__(self) -> None:
        self.write_calls = 0

    async def write_draft(self, story_card, *, conversation_id, context=None) -> Draft:
        del story_card, conversation_id, context
        self.write_calls += 1
        content = "短" * 120
        return Draft(
            content=content,
            verification=DraftVerification(
                status=VerificationStatus.PASSED,
                issues=[],
            ),
        )


class ReplyingAgent(CountingAgent):
    def __init__(self, reply: str) -> None:
        super().__init__()
        self.reply = reply

    async def analyze_turn(self, *args, **kwargs):
        analysis = await super().analyze_turn(*args, **kwargs)
        return analysis.model_copy(
            update={"reply": self.reply, "ready_to_generate": False}
        )


@pytest.mark.asyncio
async def test_question_state_stops_following_up_when_estimated_length_is_ready() -> None:
    repository = InMemoryConversationRepository()
    agent = CountingAgent()
    service = ConversationService(repository, agent)
    conversation = await service.create(uuid4())

    for index in range(4):
        conversation = await service.submit_turn(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
            answer=f"固定故事答案 {index + 1}",
        )
        assert conversation.ui_state is UIState.QUESTION

    assert agent.follow_up_calls == 3
    assert agent.analyze_calls == 4
    assert conversation.question is None
    assert "预计可整理成约" in conversation.message
    assert "skip" not in {action.type.value for action in conversation.actions}
    conversation = await service.organize(
        conversation.conversation_id, request_id=uuid4(), expected_version=conversation.version
    )
    assert conversation.question is None
    assert conversation.story_card is not None


@pytest.mark.asyncio
async def test_complete_first_answer_stays_in_chat_until_user_organizes() -> None:
    repository = InMemoryConversationRepository()
    agent = CountingAgent()
    service = ConversationService(repository, agent)
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer=(
            "去年在社区，我决定报名学习舞蹈，后来认识了新朋友，"
            "我觉得特别开心，也更有自信。"
        ),
    )

    assert conversation.ui_state is UIState.QUESTION
    assert conversation.question is None
    assert "预计可整理成约" in conversation.message
    assert conversation.story_card is None
    assert agent.analyze_calls == 1
    assert agent.follow_up_calls == 0

    conversation = await service.organize(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
    )
    assert conversation.ui_state is UIState.REVIEW
    assert conversation.story_card is not None


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["我还不想整理故事", "女儿说：“帮我整理一下吧。”"])
async def test_negative_or_quoted_organize_phrase_remains_story_content(answer: str) -> None:
    repository = InMemoryConversationRepository()
    service = ConversationService(repository, MockAgentGateway(), separate_questions=True)
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer=answer,
    )

    stored = await repository.get(conversation.conversation_id)
    assert stored is not None
    assert stored.answers == [answer]
    assert conversation.ui_state is UIState.QUESTION


@pytest.mark.asyncio
async def test_short_draft_is_not_rejected_or_rewritten_by_the_backend() -> None:
    agent = ShortDraftAgent()
    service = ConversationService(InMemoryConversationRepository(), agent)
    conversation = await service.create(uuid4())
    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="去年我第一次参加社区舞蹈课。",
    )
    conversation = await service.organize(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
    )
    conversation = await service.confirm_story_card(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
    )
    conversation = await service.generate_draft(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
    )

    assert agent.write_calls == 1
    assert len(conversation.draft.content) == 120
    assert conversation.draft.verification.status is VerificationStatus.PASSED


@pytest.mark.asyncio
async def test_next_question_targets_the_first_missing_slot() -> None:
    service = ConversationService(InMemoryConversationRepository(), MockAgentGateway())
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="去年在社区参加活动，后来认识了几位新朋友。",
    )

    assert conversation.ui_state is UIState.QUESTION
    assert conversation.question is not None
    assert conversation.question.slot.value == "action"


@pytest.mark.asyncio
async def test_acknowledgement_reply_falls_back_to_question_workflow() -> None:
    agent = ReplyingAgent("我听着。")
    service = ConversationService(
        InMemoryConversationRepository(), agent, separate_questions=True
    )
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="去年我在社区活动时认识了几位新朋友。",
    )

    assert conversation.question is not None
    assert conversation.question.text != "我听着。"
    assert conversation.question.text.endswith("？")
    assert agent.follow_up_calls == 1


@pytest.mark.asyncio
async def test_complete_question_reply_is_recomposed_in_two_call_mode() -> None:
    reply = "后来您是怎么处理这件事的？"
    agent = ReplyingAgent(reply)
    service = ConversationService(
        InMemoryConversationRepository(), agent, separate_questions=True
    )
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="去年我在社区活动时认识了几位新朋友。",
    )

    assert conversation.question is not None
    assert conversation.question.text != reply
    assert conversation.question.text.endswith("？")
    assert agent.analyze_calls == 1
    assert agent.follow_up_calls == 1


@pytest.mark.asyncio
async def test_custom_model_can_reuse_analysis_question_in_experiment_mode() -> None:
    reply = "后来您是怎么处理这件事的？"
    agent = ReplyingAgent(reply)
    service = ConversationService(
        InMemoryConversationRepository(),
        agent,
        separate_questions=True,
        reuse_analysis_question_for_custom_models=True,
    )
    conversation = await service.create(
        uuid4(), user_id="u_fast_follow_up", model_config_id="mc_deepseek"
    )

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="去年我在社区活动时认识了几位新朋友。",
    )

    assert conversation.question is not None
    assert conversation.question.text == reply
    assert agent.analyze_calls == 1
    assert agent.follow_up_calls == 0


@pytest.mark.asyncio
async def test_experiment_keeps_system_model_on_original_two_call_path() -> None:
    reply = "后来您是怎么处理这件事的？"
    agent = ReplyingAgent(reply)
    service = ConversationService(
        InMemoryConversationRepository(),
        agent,
        separate_questions=True,
        reuse_analysis_question_for_custom_models=True,
    )
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="去年我在社区活动时认识了几位新朋友。",
    )

    assert conversation.question is not None
    assert conversation.question.text != reply
    assert agent.analyze_calls == 1
    assert agent.follow_up_calls == 1


@pytest.mark.asyncio
async def test_ready_analysis_uses_workflow_reply_without_a_fixed_follow_up() -> None:
    agent = CountingAgent()
    service = ConversationService(
        InMemoryConversationRepository(), agent, separate_questions=True
    )
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer=(
            "去年在社区活动室，我主动报名学习舞蹈，后来认识了几位新朋友，"
            "演出也很顺利，我觉得特别开心和自信。"
        ),
    )

    assert conversation.question is not None
    assert "整理故事卡" not in conversation.question.text
    assert conversation.question.text == "目前的素材已经足够整理成一篇完整故事。"
    assert agent.analyze_calls == 1
    assert agent.follow_up_calls == 0


@pytest.mark.asyncio
async def test_sensitive_detail_warns_but_does_not_open_story_card() -> None:
    service = ConversationService(InMemoryConversationRepository(), MockAgentGateway())
    conversation = await service.create(uuid4())

    conversation = await service.submit_turn(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
        answer="我把手机号 13800138000 留给了社区工作人员。",
    )

    assert conversation.ui_state is UIState.QUESTION
    assert "不适合公开的信息" in conversation.message
    assert "整理故事卡" in conversation.message


@pytest.mark.asyncio
async def test_profile_personalizes_opening_and_messages_can_be_restored() -> None:
    repository = InMemoryConversationRepository()
    service = ConversationService(repository, MockAgentGateway())
    profile = UserProfile(ageRange="60–69 岁", gender="女", hobbies=["跳舞"])

    created = await service.create(uuid4(), profile)
    restored = await service.get(created.conversation_id)

    assert "跳舞" in created.question.text
    assert restored.messages == created.messages
    assert restored.messages[0].role.value == "guide"


@pytest.mark.asyncio
async def test_skip_records_refusal_and_moves_to_another_slot() -> None:
    service = ConversationService(InMemoryConversationRepository(), MockAgentGateway())
    conversation = await service.create(uuid4())

    conversation = await service.skip_question(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
    )

    assert conversation.ui_state is UIState.QUESTION
    assert conversation.question is not None
    assert conversation.question.slot.value != "event"
    assert [message.text for message in conversation.messages][-2:] == [
        "这题先跳过。",
        conversation.question.text,
    ]


@pytest.mark.asyncio
async def test_repeated_skips_keep_chat_open_until_user_organizes() -> None:
    service = ConversationService(InMemoryConversationRepository(), MockAgentGateway())
    conversation = await service.create(uuid4())

    for _ in range(6):
        conversation = await service.skip_question(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version,
        )

    assert conversation.ui_state is UIState.QUESTION
    conversation = await service.organize(
        conversation.conversation_id,
        request_id=uuid4(),
        expected_version=conversation.version,
    )
    assert conversation.ui_state is UIState.REVIEW
    assert conversation.story_card is not None
    assert conversation.story_card.event == "（待补充具体经历）"


@pytest.mark.asyncio
async def test_version_conflict_does_not_mutate_state_or_call_agent() -> None:
    repository = InMemoryConversationRepository()
    agent = CountingAgent()
    service = ConversationService(repository, agent)
    conversation = await service.create(uuid4())

    with pytest.raises(DomainError) as caught:
        await service.submit_turn(
            conversation.conversation_id,
            request_id=uuid4(),
            expected_version=conversation.version + 1,
            answer="这段内容不应被写入。",
        )

    restored = await repository.get(conversation.conversation_id)
    assert caught.value.code is ErrorCode.VERSION_CONFLICT
    assert restored is not None
    assert restored.version == conversation.version
    assert restored.answers == []
    assert agent.follow_up_calls == 0


class InterviewAgent(MockAgentGateway):
    action = None

    def __init__(self):
        self.prompts = 0

    async def analyze_turn(self, answers, **kwargs):
        return AnalyzeTurnData(
            facts={"title": "学骑车", "event": answers[-1]},
            ready_to_generate=False,
            missing_slots=["scene"], next_action=self.action,
            reply="六十二岁学会骑自行车，这件事我记下了。",
            safety_flag="review" if "隐私" in answers[-1] else "safe",
        )

    async def follow_up_question(self, *args, **kwargs):
        self.prompts += 1
        return Question(slot="scene", text="当时发生了什么？")


@pytest.mark.asyncio
async def test_no_forced_review_and_explicit_resume():
    agent = InterviewAgent()
    service = ConversationService(InMemoryConversationRepository(), agent, separate_questions=True)
    state = await service.create(uuid4())
    for turn in range(1, 9):
        state = await service.submit_turn(
            state.conversation_id, request_id=uuid4(), expected_version=state.version,
            answer=f"学骑车的片段{turn}",
        )
        assert state.question.text == "当时发生了什么？"
    assert agent.prompts == 8
    assert state.ui_state == UIState.QUESTION
    state = await service.organize(
        state.conversation_id, request_id=uuid4(), expected_version=state.version,
        intent="organize",
    )
    assert state.ui_state == UIState.REVIEW
    assert state.story_card.event == "学骑车的片段8"
    state = await service.organize(
        state.conversation_id, request_id=uuid4(), expected_version=state.version,
        intent="continue_chat",
    )
    assert state.ui_state == UIState.QUESTION and agent.prompts == 9
    state = await service.submit_turn(
        state.conversation_id, request_id=uuid4(), expected_version=state.version,
        answer="其实是在公园。",
    )
    assert state.story_card.event == "其实是在公园。"
    assert state.ui_state == UIState.QUESTION and agent.prompts == 10


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", [
    "不是小区，是公园，帮我整理一下吧。",
    "其他没什么要补充的了，帮我整理一下吧。",
    "帮我整理故事",
    "隐私，请帮我整理。",
])
async def test_organize_without_extra_question(answer):
    agent = InterviewAgent()
    agent.action = "review"
    service = ConversationService(InMemoryConversationRepository(), agent, separate_questions=True)
    state = await service.create(uuid4())
    state = await service.submit_turn(
        state.conversation_id, request_id=uuid4(), expected_version=state.version, answer=answer,
    )
    assert state.ui_state == UIState.REVIEW and agent.prompts == 0
    assert state.story_card.event == answer
    assert ("特别核对" in state.message) == ("隐私" in answer)


@pytest.mark.asyncio
@pytest.mark.parametrize("answer", ["帮我整理故事", "让我想想", "我还不想整理故事", "女儿说：“帮我整理一下吧。”"])
async def test_pause_or_quoted_request_does_not_close(answer):
    agent = InterviewAgent()
    service = ConversationService(InMemoryConversationRepository(), agent, separate_questions=True)
    state = await service.create(uuid4())
    state = await service.submit_turn(
        state.conversation_id, request_id=uuid4(), expected_version=state.version, answer=answer,
    )
    assert state.ui_state == UIState.QUESTION
    assert agent.prompts == 1
    assert state.question.text == "当时发生了什么？"

@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["respond", "clarify"])
async def test_direct_reply_wins_over_missing_slot(action):
    agent = InterviewAgent()
    agent.action = action
    service = ConversationService(InMemoryConversationRepository(), agent, separate_questions=True)
    state = await service.create(uuid4())
    state = await service.submit_turn(
        state.conversation_id, request_id=uuid4(), expected_version=state.version,
        answer="帮我整理故事",
    )
    assert state.ui_state == UIState.QUESTION
    assert agent.prompts == 0
    assert state.message == "六十二岁学会骑自行车，这件事我记下了。"


@pytest.mark.asyncio
async def test_repeated_prompt_and_failed_followup_keep_card():
    from app.agent.errors import DifyRequestError

    class Agent(InterviewAgent):
        async def analyze_turn(self, answers, **kwargs):
            result = await super().analyze_turn(answers, **kwargs)
            return result.model_copy(update={"interview_version": "3.4", "next_action": "ask"})

        async def follow_up_question(self, *args, **kwargs):
            if self.prompts == 2:
                raise DifyRequestError("workflow_failed", "test")
            return await super().follow_up_question(*args, **kwargs)

    service = ConversationService(InMemoryConversationRepository(), Agent(), separate_questions=True)
    state = await service.create(uuid4())
    replies = []
    for answer in ["参加合唱团", "以前觉得没有天赋", "现在敢上台了"]:
        state = await service.submit_turn(
            state.conversation_id, request_id=uuid4(), expected_version=state.version, answer=answer,
        )
        assert state.story_card.event == answer
        replies.append(state.message)
    assert len(set(replies)) == 3 and state.question is None
    assert "暂时没能" in state.message


@pytest.mark.asyncio
async def test_switch_repeatedly_even_if_model_only_acknowledges():
    from app.agent.contracts import Acknowledgement

    class Agent(InterviewAgent):
        async def analyze_turn(self, answers, **kwargs):
            result = await super().analyze_turn(answers, **kwargs)
            return result.model_copy(update={"interview_version": "3.4", "next_action": "ask"})

        async def follow_up_question(self, *args, **kwargs):
            if kwargs["context"]["intent"] == "change_question":
                return Acknowledgement(slot=None, text="先放一放。")
            return await super().follow_up_question(*args, **kwargs)

    service = ConversationService(InMemoryConversationRepository(), Agent(), separate_questions=True)
    state = await service.create(uuid4())
    state = await service.submit_turn(
        state.conversation_id, request_id=uuid4(), expected_version=state.version, answer="我在公园散步",
    )
    for _ in range(8):
        previous = state
        state = await service.skip_question(
            state.conversation_id, request_id=uuid4(), expected_version=state.version,
        )
        assert state.question and state.message != previous.message
        assert state.story_card == previous.story_card
        assert any(action.type == "skip" for action in state.actions)


@pytest.mark.asyncio
async def test_card_update_reminders_count_only_new_material():
    class Agent(InterviewAgent):
        async def analyze_turn(self, answers, **kwargs):
            result = await super().analyze_turn(answers, **kwargs)
            return result.model_copy(update={
                "interview_version": "3.4", "next_action": "ask", "ready_to_generate": True,
            })

    service = ConversationService(InMemoryConversationRepository(), Agent(), separate_questions=True)
    state = await service.create(uuid4())

    async def change(method, **kwargs):
        nonlocal state
        state = await method(state.conversation_id, request_id=uuid4(), expected_version=state.version, **kwargs)
        return state.messages[-1].card_updates

    assert await change(service.submit_turn, answer="第一次排练") == 0
    assert state.ui_state == UIState.REVIEW
    assert await change(service.organize, intent="continue_chat") == 0
    assert await change(service.skip_question) == 0
    assert await change(service.submit_turn, answer="后来认识了邻居") == 1
    assert await change(service.submit_turn, answer="后来认识了邻居。") == 1
    for i, expected in enumerate([2, 3, 1, 2, 3]):
        assert await change(service.submit_turn, answer=f"片段{i}") == expected
        assert state.ui_state == UIState.QUESTION
        state = await service.get(state.conversation_id)
        assert state.messages[-1].card_updates == expected
    await change(service.organize)
    assert state.ui_state == UIState.REVIEW
    assert await change(service.organize, intent="continue_chat") == 0
    assert await change(service.submit_turn, answer="补充新片段") == 1


@pytest.mark.asyncio
@pytest.mark.parametrize("action", ["respond", "ask", "review"])
async def test_correction_survives_interview_routing(action):
    class Agent(InterviewAgent):
        async def analyze_turn(self, answers, **kwargs):
            result = await super().analyze_turn(answers, **kwargs)
            return result.model_copy(update={
                "interview_version": "3.4", "next_action": action,
                "ready_to_generate": action == "review",
                "correction_feedback": "已改成初中同学，人数也去掉了。",
                "writing_constraints": "不写人数",
            })

    repo = InMemoryConversationRepository()
    service = ConversationService(repo, Agent(), separate_questions=True)
    state = await service.create(uuid4())
    state = await service.submit_turn(
        state.conversation_id, request_id=uuid4(), expected_version=state.version,
        answer="是初中同学，人数不用写。",
    )
    assert state.message.startswith("已改成初中同学，人数也去掉了。")
    saved = await service._require_conversation(state.conversation_id)
    assert service._context(saved)["writing_constraints"] == "不写人数"
