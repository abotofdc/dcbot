# 将py文件中的"""字符串转换为json字符串
import json
from pathlib import Path

HOW_TO_TRADE_EN = """
- __**How to create an offer?**__
    - Click on 🪙︙Create an offer in 🔄┋create
    - Select one of the options and enter in your offer for a rate of 0.134 enter 134
    - The offer will be sent to one of the display channels for someone to accept it.
    - You can also remove you listing in the display channels.

- __**How to accept an offer?**__
    - Click on ✔️ within one of the display channels, A private ticket will be created with you and the other user.
    - Check who you are trading by confirming UID match via sythe or other methods.

- __**Who goes first?**__
    - That would be upto the two of you to deside, the server admin will not be held responsible so do your own checks!

- __**Complete a trade**__
    - Use the commad !c to mark the trade as complete, False completions will not be tolerated! 
""".strip()

HOW_TO_TRADE_ZH = """
- __**如何创建挂单？**__
    - 点击 🔄┋create 频道中的 🪙︙Create an offer
    - 选择其中一个选项并输入你的挂单，例如输入 134 表示挂单价格为 0.134
    - 挂单将会发送到展示频道，等待其他用户接受。
    - 你也可以在展示频道中移除你的挂单。
- __**如何接受挂单？**__
    - 在展示频道中点击 ✔️，将会创建一个私密的工单，只有你和对方可以看到。
    - 通过 sythe 或其他方式确认交易双方的 UID 是否匹配，以确保交易安全。
- __**谁先发货？**__
    - 由双方自行协商决定，服务器管理员不承担责任，请自行核实交易安全。
- __**完成交易**__
    - 使用命令 !c 标记交易为完成，虚假完成将不被容忍！
""".strip()

SERVER_RULES_EN = """
- __**Disclaimer of Liability:**__
    - All trades and transactions conducted through this server are done at your own risk.
    - The server and its staff bear no responsibility for any trades, bans, or in-game mutes.
    - All donations are non-refundable and cannot be transferred to another user.
- __**Decimal Places for Offers:**__
    - Listing rates must use at most three decimal places (e.g. 0.195) to prevent petty undercutting.
    - Do not repost the same offer solely to undercut by tiny rate changes.
- __**Transcripts:**__
    - Trade transcripts are available on the admin's server only. You may request a specific trade ticket and we will send it to you via email.
    - Transcripts are not sent by DM.
- __**Trade System Abuse:**__
    - Any abuse of the trade system may result in revocation of trade privileges or removal from the server, regardless of donations.
    - This includes spam posting, excessive undercutting, falsifying completions, and bypassing any limits.
    - Do not repeatedly delete and repost listings to hoist the bottom of a channel.
- __**Staff Vouching:**__
    - Server staff will never vouch for trades or traders.
    - Claims such as "staff knows me" or "I trade with staff often" are not endorsements and will not be treated as such.
    - You are responsible for doing your own checks before trading.
- __**Sponsorships:**__
    - Paid sponsorships are advertising only — not a vouch, guarantee, or endorsement from this server.
    - Sponsors are not immune to the rules; violations may still result in a ban.
- __**Use finishe Vouch Pages:**__
    - Do not use another member's Forum vouch/feedback thread or ask for vouches /Feedbacks on someone else's page.
    - Build your own reputation through your own vouches/feedbacks.
    - Link your own vouch/feedback thread to your account. Use the server's vouch /Feedback system in tickets instead of sending Forum links.
- __**Trading on Behalf of Others:**__
    - If someone trades on your account or on your behalf, you remain fully responsible for their actions.
    - Staff action against a proxy or alt trader may also apply to the account owner.
- __**Server Invites:**__
    - Do not invite users to any other server or website — this will result in a ban.
- __**Direct Messaging:**__
    - NEVER Advertise in users Direct Messages.
    - Do not DM to buy or sell gold to bypass the listing and ticket system.
    - Always use the ticket system.
    - Falsifying or manipulating completed trade counts will result in a reset and/or trade ban.
- __**Weekly Trade Limits:**__
    - Weekly trade limits apply based on your donation and are enforced automatically.
    - Hitting your cap removes sales channel access until the Monday reset or until you have an active subscription.
    - Attempting to bypass limits with alts or referral abuse may result in a ban.
- __**Crypto & Payments:**__
    - Do not accept or start a trade if you cannot pay immediately, unless both parties explicitly agree otherwise in ticket.
    - When paying by crypto, use the wallet address confirmed in ticket.
    - If no payment timeframe is agreed in ticket, payment must be sent within 10 minutes.
    - Deliberately delaying payment after receiving GP, or sending the wrong amount without agreement, may be treated as scam behaviour.
    - Chargebacks or payment reversals after a completed trade will result in a trade ban.
- __**Alt Accounts & Ban Evasion:**__
    - Using alternate accounts to bypass a trade ban, weekly limit, or prior removal is not allowed.
    - Staff may link accounts by behaviour, payment details, or other evidence at their discretion.
- __**Fixed Rate Listings:**__
    - When a listing shows Fixed Rate, both parties should treat that price as agreed.
    - Only open fixed-rate listings if you accept the rate shown.
    - If you want to negotiate, use a listing without Fixed Rate.
"""

SERVER_RULES_ZH = """
- __**免责声明:**__
    - 本服务器不对任何交易或交易结果承担责任，所有交易风险由用户自行承担。
    - 服务器及其工作人员不对任何交易、封禁或游戏内禁言负责。
    - 所有捐赠均不可退款，也不可转让给其他用户。
- __**挂单小数位数:**__
    - 挂单价格最多使用三位小数（例如 0.195），以防止恶意压价。
    - 不要仅为了微小的价格差异而重复发布相同的挂单。
- __**交易记录:**__
    - 交易记录仅在管理员的服务器上提供。您可以请求特定的交易工单，我们将通过电子邮件发送给您。
    - 交易记录不会通过私信发送。
- __**交易系统滥用:**__
    - 任何滥用交易系统的行为可能导致交易权限被撤销或被移出服务器，无论是否有捐赠。
    - 这包括垃圾信息发布、过度压价、虚假完成以及绕过任何限制。
    - 不要反复删除和重新发布挂单以提升频道底部位置。
- __**工作人员担保:**__
    - 服务器工作人员不会为交易或交易者提供担保。
    - 声称“工作人员认识我”或“我经常与工作人员交易”并不构成担保，也不会被视为担保。
    - 您有责任在交易前自行核实交易安全。
- __**赞助:**__
    - 付费赞助仅为广告 — 并非本服务器的担保、保证或认可。
    - 赞助商并不免于规则；违规行为仍可能导致封禁。
- __**使用担保页面:**__
    - 不要使用其他成员的论坛担保/反馈主题，也不要在他人的页面上请求担保/反馈。
    - 通过您自己的担保/反馈建立您的声誉。
    - 将您自己的担保/反馈主题链接到您的账户。请在工单中使用服务器的担保/反馈系统，而不是发送论坛链接。
- __**代表他人交易:**__
    - 如果有人代表您或使用您的账户进行交易，您仍需对其行为承担全部责任。
    - 对代理或备用账户交易者的工作人员操作也可能适用于账户所有者。
- __**服务器邀请:**__
    - 不要邀请用户加入任何其他服务器或网站 — 这将导致封禁。
- __**直接消息:**__
    - 切勿在用户的直接消息中进行广告宣传。
    - 不要通过私信购买或出售金币以绕过挂单和工单系统。
    - 始终使用工单系统。
    - 伪造或操纵已完成交易的计数将导致重置和/或交易封禁。
- __**每周交易限制:**__
    - 每周交易限制根据您的捐赠情况自动执行。
    - 达到上限后，将移除销售频道访问权限，直到周一重置或您拥有有效的订阅。
    - 试图通过备用账户或推荐滥用来绕过限制可能会导致封禁。
- __**加密货币与支付:**__
    - 如果您无法立即付款，请不要接受或开始交易，除非双方在工单中明确同意。
    - 使用加密货币付款时，请使用工单中确认的钱包地址。
    - 如果工单中未约定付款时间，必须在 10 分钟内发送付款。
    - 在收到金币后故意延迟付款，或在未达成协议的情况下发送错误金额，可能被视为诈骗行为。
    - 完成交易后进行退款或支付撤销将导致交易封禁。
- __**备用账户与规避封禁:**__
    - 使用备用账户绕过交易封禁、每周限制或先前的移除是不允许的。
    - 工作人员可以根据行为、支付详情或其他证据自行关联账户。
- __**固定价格挂单:**__
    - 当挂单显示固定价格时，双方应将该价格视为已达成协议。
    - 仅在您接受所示价格时才打开固定价格挂单。
    - 如果您想协商，请使用没有固定价格的挂单。
"""

data = {
    "HOW_TO_TRADE_EN": HOW_TO_TRADE_EN,
    "HOW_TO_TRADE_ZH": HOW_TO_TRADE_ZH,
    "SERVER_RULES_EN": SERVER_RULES_EN,
    "SERVER_RULES_ZH": SERVER_RULES_ZH,
}

if __name__ == "__main__":
    cur_dir = Path(__file__).parent


    json_str = json.dumps(data, ensure_ascii=False, indent=4)
    with open(f"{cur_dir}/output.json", "w", encoding="utf-8") as f:
        f.write(json_str)
        f.flush()
