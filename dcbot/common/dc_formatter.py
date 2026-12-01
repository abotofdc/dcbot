import wcwidth


class DCFormatter:

    @staticmethod
    def wc_ljust(s: str, width: int, fillchar: str = ' ') -> str:
        """支持 Emoji / 中文字符的左对齐"""
        # 计算视觉显示宽度
        display_width = sum(wcwidth.wcwidth(c) for c in s)
        # 计算需要补充的空格数
        padding = max(0, width - display_width)
        return s + fillchar * padding

    @staticmethod
    def dc_format_kv_line_small(k: str, v: str, width: int = 25) -> str:
        """统一格式化面板中的单行 Key-Value 文本"""
        return f"`{DCFormatter.wc_ljust(k, width)}` : {v}"

    @staticmethod
    def dc_format_kv_line_titled(k: str, v: str, level: int = 1, width: int = 25) -> str:
        """统一格式化面板中的单行 Key-Value 文本"""
        return f"{'#' * level} `{DCFormatter.wc_ljust(k, width)}` : {v}"

    @staticmethod
    def dc_format_kv_line_medium(k: str, v: str, width: int = 25) -> str:
        """统一格式化面板中的单行 Key-Value 文本"""
        return f"### {DCFormatter.wc_ljust(k, width)} : {v}"