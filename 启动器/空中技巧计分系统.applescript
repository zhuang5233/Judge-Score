on run
    try
        set appPath to POSIX path of (path to me)
        set baseDir to do shell script "cd -P " & quoted form of appPath & " && cd -P .. && pwd -P"
        do shell script quoted form of (baseDir & "/启动空中技巧计分主机.command") & " --app"
    on error errText
        display alert "空中技巧计分系统启动失败" message errText as critical buttons {"好"} default button "好"
    end try
end run
