@echo off
:: 设置编码为 UTF-8，防止中文路径或乱码问题
chcp 65001 >nul

:: 1. 获取 CPU 架构（等同于 uname -m）
:: Windows 下通常使用 PROCESSOR_ARCHITECTURE 环境变量（如 AMD64、ARM64）
set "cpu_fw=%PROCESSOR_ARCHITECTURE%"
if "%cpu_fw%"=="AMD64" set "cpu_fw=x86_64"

:: 2. 读取版本号（等同于 cat ../version）
:: 使用 PowerShell 读取上一级目录的 version 文件内容并去除首尾空格
for /f "delims=" %%i in ('powershell -Command "(Get-Content -Path '.\version' -Raw).Trim()"') do set "version=%%i"

echo [信息] 当前架构: %cpu_fw%
echo [信息] 版本号: %version%

:: 3. 执行 Docker 构建
docker build --build-arg LOCAL_CPU_ARCH=%cpu_fw% -t dcbot-%cpu_fw%:%version% .

:: 4. 导出 Docker 镜像
docker save -o .\build\dcbot_%cpu_fw%_%version% dcbot-%cpu_fw%:%version%

echo [成功] 脚本执行完毕！
pause