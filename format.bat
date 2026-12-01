@echo off
chcp 65001 >nul
echo 正在使用 yapf 格式化当前目录及所有子目录下的 Python 代码...

:: 检查是否安装了 yapf
where yapf >nul 2>&1
if %errorlevel% neq 0 (
    echo [错误] 未检测到 yapf，请先运行: pip install yapf
    pause
    exit /b 1
)

:: -r/--recursive 表示递归处理子目录，-i/--in-place 表示直接原地修改文件
yapf -r -i ./dcbot

if %errorlevel% equ 0 (
    echo [完成] 所有 .py 文件格式化完毕！
) else (
    echo [警告] 格式化过程中可能遇到某些错误。
)

pause