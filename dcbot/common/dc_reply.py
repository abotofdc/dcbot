import discord


async def safe_reply(interaction: discord.Interaction, content: str, ephemeral: bool = True):
    """根据 interaction 的当前状态，自动选择用 response 还是 followup 回复"""
    if interaction.response.is_done():
        # 已经响应过了（或者被 defer 了），用 followup
        await interaction.followup.send(content, ephemeral=ephemeral)
    else:
        # 还没响应过，用常规 response
        await interaction.response.send_message(content, ephemeral=ephemeral)
