from aiogram.fsm.state import State, StatesGroup


class ChannelStates(StatesGroup):
    waiting_channel_input = State()


class PostStates(StatesGroup):
    waiting_text = State()
    waiting_media_file = State()
    waiting_button_text = State()
    waiting_button_url = State()
    waiting_button_bot_text = State()
    waiting_button_counter_goal = State()
    waiting_schedule_time = State()


class GiveawayStates(StatesGroup):
    waiting_text = State()
    waiting_field_value = State()
    waiting_prizes_list = State()


class BroadcastStates(StatesGroup):
    waiting_target = State()
    waiting_message = State()
    waiting_confirm = State()


class AdminUserStates(StatesGroup):
    waiting_user_id = State()
    waiting_user_all_chats = State()
    waiting_first_seen = State()
    waiting_msg_add = State()


class IrisTransferStates(StatesGroup):
    waiting_text = State()
