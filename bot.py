"""
Discord 편제 관리 봇 - 단일 Python 파일
필요 패키지: py -m pip install -U discord.py

실행:
  Windows PowerShell:
    $env:DISCORD_TOKEN="봇_토큰"
    py bot.py

  macOS/Linux:
    export DISCORD_TOKEN="봇_토큰"
    python3 bot.py

사용:
  /편제                 현재 서버의 편제 보기
  /편제관리             편제 추가/수정/삭제 버튼 열기

동작 방식:
- 슬래시 명령어를 전역 동기화하므로 봇이 이미 들어가 있는 서버에도 반영됩니다.
- 명령어를 코드에 추가/수정한 뒤 봇을 재시작하면 다시 동기화됩니다.
- 전역 명령어 반영은 Discord 쪽에서 다소 시간이 걸릴 수 있습니다.
- 봇을 재초대할 필요는 없습니다. 단, 기존 초대 승인에 applications.commands 권한이
  포함되어 있어야 합니다. 누락된 경우에만 권한 설정을 확인해야 합니다.
- 편제 내용은 bot.py와 같은 폴더에 자동 생성되는 roster_data.json에 저장됩니다.
  따라서 배포하는 파이썬 코드는 bot.py 하나이며, 데이터는 재시작 후에도 보존됩니다.

보안:
- 토큰을 코드에 적거나 다른 사람에게 보내지 마세요.
- DISCORD_TOKEN 환경 변수로 토큰을 설정하세요.
"""

import os
import json
import logging
from pathlib import Path

import discord
from discord import app_commands
from discord.ext import commands

# -------------------- 기본 설정 --------------------

TOKEN = os.getenv("DISCORD_TOKEN")
DATA_FILE = Path(__file__).with_name("roster_data.json")

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s | %(levelname)s | %(message)s"
)

intents = discord.Intents.default()
bot = commands.Bot(command_prefix="!", intents=intents)


# -------------------- 데이터 저장/불러오기 --------------------

def load_data() -> dict:
    if not DATA_FILE.exists():
        return {}
    try:
        with DATA_FILE.open("r", encoding="utf-8") as file:
            data = json.load(file)
        return data if isinstance(data, dict) else {}
    except (json.JSONDecodeError, OSError):
        logging.exception("편제 데이터 파일을 읽지 못했습니다.")
        return {}


roster_data = load_data()


def get_roster(guild_id: int) -> list:
    value = roster_data.get(str(guild_id), [])
    return value if isinstance(value, list) else []


def save_data() -> None:
    DATA_FILE.parent.mkdir(parents=True, exist_ok=True)
    temp_file = DATA_FILE.with_suffix(".tmp")
    with temp_file.open("w", encoding="utf-8") as file:
        json.dump(roster_data, file, ensure_ascii=False, indent=2)
    temp_file.replace(DATA_FILE)


def set_roster(guild_id: int, entries: list) -> None:
    roster_data[str(guild_id)] = entries
    save_data()


# -------------------- 편제 표시 --------------------

def make_roster_embed(guild: discord.Guild) -> discord.Embed:
    entries = get_roster(guild.id)
    embed = discord.Embed(
        title=f"📋 {guild.name} 편제",
        color=discord.Color.blurple()
    )

    if not entries:
        embed.description = "아직 등록된 편제가 없습니다.\n`/편제관리`로 항목을 추가해 주세요."
    else:
        # Discord 임베드 설명 길이 제한을 넘지 않도록 분할합니다.
        lines = []
        for index, entry in enumerate(entries, start=1):
            name = str(entry.get("name", "이름 없음")).strip()
            detail = str(entry.get("detail", "")).strip()
            line = f"**{index}. {name}**"
            if detail:
                line += f"\n{detail}"
            lines.append(line)

        description = ""
        for line in lines:
            addition = ("\n\n" if description else "") + line
            if len(description) + len(addition) > 3900:
                embed.description = description
                embed.add_field(
                    name="계속",
                    value="편제 내용이 길어 일부 항목은 표시되지 않았습니다.",
                    inline=False
                )
                return embed
            description += addition
        embed.description = description

    embed.set_footer(text="이 편제는 현재 서버에만 저장됩니다.")
    return embed


# -------------------- 편제 입력 모달 --------------------

class AddRosterModal(discord.ui.Modal, title="편제 항목 추가"):
    item_name = discord.ui.TextInput(
        label="항목 이름 / 직책",
        placeholder="예: 운영팀장",
        max_length=100
    )
    detail = discord.ui.TextInput(
        label="설명 / 소속 / 인원 등",
        placeholder="예: 운영팀 관리 및 공지 담당",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=1000
    )

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "서버 안에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        entries = get_roster(interaction.guild_id)
        entries.append({
            "name": str(self.item_name).strip(),
            "detail": str(self.detail).strip()
        })
        set_roster(interaction.guild_id, entries)
        await interaction.response.send_message(
            "편제 항목을 추가했습니다.", ephemeral=True
        )


class EditRosterModal(discord.ui.Modal, title="편제 항목 수정"):
    item_name = discord.ui.TextInput(
        label="수정할 항목 이름 / 직책",
        max_length=100
    )
    detail = discord.ui.TextInput(
        label="수정할 설명",
        style=discord.TextStyle.paragraph,
        required=False,
        max_length=1000
    )

    def __init__(self, index: int, current: dict):
        super().__init__()
        self.index = index
        self.item_name.default = str(current.get("name", ""))[:100]
        self.detail.default = str(current.get("detail", ""))[:1000]

    async def on_submit(self, interaction: discord.Interaction):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "서버 안에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        entries = get_roster(interaction.guild_id)
        if self.index >= len(entries):
            await interaction.response.send_message(
                "해당 항목이 이미 삭제되었습니다. 관리 창을 다시 열어 주세요.",
                ephemeral=True
            )
            return

        entries[self.index] = {
            "name": str(self.item_name).strip(),
            "detail": str(self.detail).strip()
        }
        set_roster(interaction.guild_id, entries)
        await interaction.response.send_message(
            "편제 항목을 수정했습니다.", ephemeral=True
        )


# -------------------- 편제 관리 버튼 --------------------

class RosterManager(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=300)

    @discord.ui.button(label="항목 추가", style=discord.ButtonStyle.success, emoji="➕")
    async def add_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        await interaction.response.send_modal(AddRosterModal())

    @discord.ui.button(label="항목 수정", style=discord.ButtonStyle.primary, emoji="✏️")
    async def edit_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "서버 안에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        entries = get_roster(interaction.guild_id)
        if not entries:
            await interaction.response.send_message(
                "수정할 항목이 없습니다. 먼저 항목을 추가해 주세요.",
                ephemeral=True
            )
            return

        options = [
            discord.SelectOption(
                label=str(entry.get("name", "이름 없음"))[:100],
                description=(str(entry.get("detail", ""))[:100] or None),
                value=str(index)
            )
            for index, entry in enumerate(entries[:25])
        ]
        await interaction.response.send_message(
            "수정할 항목을 선택해 주세요.",
            view=EditRosterSelect(options),
            ephemeral=True
        )

    @discord.ui.button(label="항목 삭제", style=discord.ButtonStyle.danger, emoji="🗑️")
    async def delete_button(
        self, interaction: discord.Interaction, button: discord.ui.Button
    ):
        if interaction.guild_id is None:
            await interaction.response.send_message(
                "서버 안에서만 사용할 수 있습니다.", ephemeral=True
            )
            return

        entries = get_roster(interaction.guild_id)
        if not entries:
            await interaction.response.send_message(
                "삭제할 항목이 없습니다.", ephemeral=True
            )
            return

        options = [
            discord.SelectOption(
                label=str(entry.get("name", "이름 없음"))[:100],
                value=str(index)
            )
            for index, entry in enumerate(entries[:25])
        ]
        await interaction.response.send_message(
            "삭제할 항목을 선택해 주세요.",
            view=DeleteRosterSelect(options),
            ephemeral=True
        )


class EditRosterSelect(discord.ui.View):
    def __init__(self, options):
        super().__init__(timeout=120)
        select = discord.ui.Select(
            placeholder="수정할 편제 항목 선택",
            options=options
        )
        select.callback = self.select_callback
        self.add_item(select)

    async def select_callback(self, interaction: discord.Interaction):
        index = int(interaction.data["values"][0])
        entries = get_roster(interaction.guild_id)
        if index >= len(entries):
            await interaction.response.send_message(
                "항목을 찾을 수 없습니다. 다시 시도해 주세요.", ephemeral=True
            )
            return
        await interaction.response.send_modal(EditRosterModal(index, entries[index]))


class DeleteRosterSelect(discord.ui.View):
    def __init__(self, options):
        super().__init__(timeout=120)
        select = discord.ui.Select(
            placeholder="삭제할 편제 항목 선택",
            options=options
        )
        select.callback = self.select_callback
        self.add_item(select)

    async def select_callback(self, interaction: discord.Interaction):
        index = int(interaction.data["values"][0])
        entries = get_roster(interaction.guild_id)
        if index >= len(entries):
            await interaction.response.send_message(
                "항목을 찾을 수 없습니다. 다시 시도해 주세요.", ephemeral=True
            )
            return
        removed = entries.pop(index)
        set_roster(interaction.guild_id, entries)
        await interaction.response.send_message(
            f"**{removed.get('name', '항목')}** 항목을 삭제했습니다.",
            ephemeral=True
        )


# -------------------- 슬래시 명령어 --------------------

@app_commands.command(name="편제", description="현재 서버의 편제를 확인합니다.")
@app_commands.guild_only()
async def roster_command(interaction: discord.Interaction):
    await interaction.response.send_message(
        embed=make_roster_embed(interaction.guild)
    )


@app_commands.command(name="편제관리", description="편제 항목을 추가하거나 수정/삭제합니다.")
@app_commands.guild_only()
@app_commands.default_permissions(manage_guild=True)
async def roster_manage_command(interaction: discord.Interaction):
    # 기본적으로 서버 관리 권한이 있는 사용자에게만 관리 메뉴를 표시합니다.
    if not interaction.user.guild_permissions.manage_guild:
        await interaction.response.send_message(
            "편제 관리는 **서버 관리** 권한이 있는 사용자만 사용할 수 있습니다.",
            ephemeral=True
        )
        return

    await interaction.response.send_message(
        "아래 버튼으로 편제를 관리하세요. 이 메뉴는 본인에게만 보입니다.",
        view=RosterManager(),
        ephemeral=True
    )


bot.tree.add_command(roster_command)
bot.tree.add_command(roster_manage_command)


# -------------------- 시작 및 자동 동기화 --------------------

@bot.event
async def on_ready():
    # 전역 동기화는 기존 서버에도 명령어 변경사항을 배포합니다.
    # 서버별 guild sync를 반복할 필요가 없고, 재초대도 필요하지 않습니다.
    try:
        synced = await bot.tree.sync()
        logging.info("로그인: %s", bot.user)
        logging.info("전역 슬래시 명령어 동기화 완료: %d개", len(synced))
    except discord.HTTPException:
        logging.exception("명령어 동기화에 실패했습니다.")


if __name__ == "__main__":
    if not TOKEN:
        raise SystemExit(
            "DISCORD_TOKEN 환경 변수가 없습니다. 파일 상단의 실행 방법을 확인하세요."
        )
    bot.run(TOKEN)
