on run
    try
        set picks to choose file with prompt "音声タイトルを設定する MP4 または M4V を選択してください。" of type {"mp4", "m4v"} with multiple selections allowed
        my processMovies(picks)
    on error number -128
        return
    end try
end run

on open picks
    my processMovies(picks)
end open

on processMovies(picks)
    if (count of picks) is 0 then return
    set toolPath to POSIX path of (path to resource "infuse_title.py")
    set baseCmd to "export PATH=/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin; python3 -I " & quoted form of toolPath
    try
        set firstPath to POSIX path of (item 1 of picks)
        set labelText to "音声トラックの name"
        if (count of picks) > 1 then set labelText to labelText & "（" & (count of picks) & "本中、先頭の動画）"
        try
            set trackText to do shell script baseCmd & " --names -- " & quoted form of firstPath
        on error reasonText number errorCode
            if errorCode is -128 then return
            set trackText to "名前を取得できませんでした。" & return & reasonText
        end try
        set promptText to labelText & return & trackText & return & return & "「個別編集」でタイトルや言語を設定するか、「自動コピー」で各動画の name を使用します。" & return & return & "元動画は残し、同じフォルダに別名で保存します。NASの動画はMacで処理してから戻します。"
        set choice to button returned of (display dialog promptText with title "音声トラックの設定方法" buttons {"キャンセル", "個別編集", "自動コピー"} default button 3 cancel button 1)
        if choice is "個別編集" then
            if (count of picks) > 1 then
                set editMode to button returned of (display dialog "最初の動画で設定したタイトルや言語を、全動画の同じ音声番号に適用できます。" & return & return & "音声の数や形式、チャンネル数、言語の並びが違う動画は除外します。音声の内容や役割の違いは判別できません。" with title "複数ファイルの編集" buttons {"中止", "1本ずつ編集", "一括適用"} default button 3 cancel button 1)
                if editMode is "一括適用" then
                    try
                        my editMovie(baseCmd, POSIX path of (item 1 of picks), picks)
                    on error msg number errNum
                        if errNum is not -128 then display dialog msg with title "処理結果をご確認ください" buttons {"OK"} default button 1
                    end try
                    return
                end if
            end if
            repeat with itemRef in picks
                try
                    my editMovie(baseCmd, POSIX path of itemRef, {})
                on error msg number errNum
                    if errNum is -128 then return
                    display dialog msg with title "編集できませんでした" buttons {"OK"} default button 1
                end try
            end repeat
            return
        end if
    on error number -128
        return
    end try
    set cmd to baseCmd & " --summary --"
    repeat with itemRef in picks
        set cmd to cmd & space & quoted form of (POSIX path of itemRef)
    end repeat
    set progress total steps to -1
    set progress description to "音声トラック名をコピーしています"
    set progress additional description to ((count of picks) as text) & " 件のファイルを順番に処理しています。"
    try
        set reportText to do shell script cmd
        set heading to "処理が完了しました"
    on error messageText number errorCode
        if errorCode is -128 then return
        set reportText to messageText
        set heading to "処理結果をご確認ください"
    end try
    set progress total steps to 0
    display dialog reportText with title heading buttons {"OK"} default button "OK"
end processMovies

on editMovie(baseCmd, filePath, batchFiles)
    set fileArg to " -- " & quoted form of filePath
    set rows to paragraphs of (do shell script baseCmd & " --fields" & fileArg)
    set movieName to item 1 of rows
    set numTracks to ((count of rows) - 1) div 2
    set batchMode to (count of batchFiles) > 1
    set saveArgs to fileArg
    if batchMode then
        set saveArgs to " --summary --"
        repeat with aFile in batchFiles
            set saveArgs to saveArgs & space & quoted form of (POSIX path of aFile)
        end repeat
        set movieName to "一括適用の基準　" & movieName
    end if
    set optionsList to {"タイトルのみ", "言語のみ", "タイトルと言語"}
    set selectionList to choose from list optionsList with title "音声トラックの編集" with prompt movieName & return & "編集する項目を選択してください。" default items {"タイトルのみ"} OK button name "次へ" cancel button name "中止"
    if selectionList is false then error number -128
    set editKind to item 1 of selectionList
    set languagesList to {"変更なし", "jpn　日本語", "eng　英語", "zho　中国語", "kor　韓国語", "fra　フランス語", "deu　ドイツ語", "ita　イタリア語", "spa　スペイン語", "por　ポルトガル語", "rus　ロシア語", "tha　タイ語", "und　未指定"}
    set selectedLanguages to {}
    set edits to {}
    repeat with n from 1 to numTracks
        set initialVal to item (2 * n + 1) of rows
        set end of selectedLanguages to "変更なし"
        if initialVal is "=" or editKind is "言語のみ" then
            set end of edits to ""
        else
            set end of edits to text 2 thru -1 of initialVal
        end if
    end repeat
    set n to 1
    repeat
        repeat while n ≤ numTracks
            set promptText to movieName & return & return & item (2 * n) of rows & return & return & "Infuse に表示するタイトルを入力してください。" & return & "空欄の場合、このトラックは変更しません。"
            set backLabel to "戻る"
            if n is 1 then set backLabel to "この動画をスキップ"
            if n is 1 and batchMode then set backLabel to "取り消す"
            set nextLabel to "次へ"
            if n is numTracks then set nextLabel to "確認"
            set goBack to false
            if editKind is not "言語のみ" then
                if editKind is "タイトルと言語" then set nextLabel to "言語へ"
                set answer to display dialog promptText with title "音声タイトルの編集" default answer (item n of edits) buttons {"中止", backLabel, nextLabel} default button 3 cancel button 1
                set item n of edits to text returned of answer
                set goBack to (button returned of answer is backLabel)
            end if
            if not goBack and editKind is not "タイトルのみ" then
                set langPrompt to movieName & return & item (2 * n) of rows & return & "音声の言語を選択してください。"
                set languageAnswer to choose from list languagesList with title "音声の言語" with prompt langPrompt default items {item n of selectedLanguages} OK button name "決定" cancel button name "中止"
                if languageAnswer is false then error number -128
                set item n of selectedLanguages to item 1 of languageAnswer
            end if
            if goBack then
                if n is 1 then return
                set n to n - 1
            else
                set n to n + 1
            end if
        end repeat
        set cmd to baseCmd
        set recap to movieName & return
        repeat with i from 1 to numTracks
            set t to item i of edits
            set cmd to cmd & " --set-title=" & quoted form of t
            set chosenLang to item i of selectedLanguages
            set langCode to ""
            if chosenLang is not "変更なし" then set langCode to text 1 thru 3 of chosenLang
            set cmd to cmd & " --set-language=" & quoted form of langCode
            if t is "" then set t to "（変更なし）"
            if editKind is "言語のみ" then set t to ""
            if editKind is not "タイトルのみ" then set t to t & "　言語 " & chosenLang
            set recap to recap & return & "音声 " & i & "　" & t
        end repeat
        if batchMode then
            set previewText to do shell script cmd & " --preview" & saveArgs
            set recap to recap & return & return & previewText
        end if
        set reply to button returned of (display dialog recap & return & return & "元の動画と同じフォルダに別名で保存します。" with title "タイトルと言語の確認" buttons {"中止", "戻る", "保存"} default button 3 cancel button 1)
        if reply is "保存" then exit repeat
        set n to 1
    end repeat
    if batchMode then
        set progress total steps to -1
        set progress description to "各動画の音声タイトルを設定しています"
        set resultText to do shell script cmd & saveArgs
        set progress total steps to 0
        display dialog resultText with title "一括編集の結果" buttons {"OK"} default button 1
        return
    end if
    set resultText to do shell script cmd & fileArg
    display dialog (last paragraph of resultText) with title "編集結果" buttons {"OK"} default button 1
end editMovie
