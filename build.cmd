@echo off
setlocal
pushd "%~dp0" || exit /b 1
if not exist build mkdir build
set "TEMP=%CD%\build"
set "TMP=%TEMP%"
set "CSC=%WINDIR%\Microsoft.NET\Framework64\v4.0.30319\csc.exe"
set "SPEECH="
for /r "%WINDIR%\Microsoft.NET\assembly\GAC_MSIL\System.Speech" %%f in (System.Speech.dll) do if exist "%%f" set "SPEECH=%%f"
if not defined SPEECH goto fail
set "FLAGS=/nologo /warnaserror+ /platform:x64 /optimize+ /reference:System.Net.Http.dll /reference:System.Web.Extensions.dll"
"%CSC%" %FLAGS% /reference:"%SPEECH%" /target:winexe /out:build\Perch.exe src\*.cs || goto fail
copy /y src\Perch.exe.config build\Perch.exe.config >nul || goto fail
echo Built build\Perch.exe
if /i "%~1"=="smoke" (
    "%CSC%" %FLAGS% /define:SMOKE /reference:"%SPEECH%" /target:exe /main:Perch.Smoke /out:build\Smoke.exe src\*.cs tests\*.cs || goto fail
    build\Smoke.exe || goto fail
    goto done
)
if /i not "%~1"=="test" goto done
"%CSC%" %FLAGS% /reference:"%SPEECH%" /target:exe /main:Perch.Tests /out:build\Tests.exe src\*.cs tests\*.cs || goto fail
build\Tests.exe || goto fail
:done
popd
exit /b 0
:fail
echo Build or tests failed
popd
exit /b 1
