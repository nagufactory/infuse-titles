use framework "AppKit"
use scripting additions

on versionedTitle(headingText)
    set appBundle to current application's NSBundle's mainBundle()
    set versionText to (appBundle's objectForInfoDictionaryKey:"CFBundleShortVersionString") as text
    return headingText & "　v" & versionText
end versionedTitle

on hasProgressBar(aView)
    if (aView's isKindOfClass:(current application's NSProgressIndicator)) as boolean then return true
    repeat with childView in (aView's subviews())
        if my hasProgressBar(contents of childView) then return true
    end repeat
    return false
end hasProgressBar

on finishProgress()
    set progress completed steps to 0
    set progress total steps to 0
    set progress description to ""
    set progress additional description to ""
    -- The applet can keep its progress panel visible until the open handler returns.
    set theApp to current application's NSApplication's sharedApplication()
    repeat with w in (theApp's orderedWindows())
        if my hasProgressBar(w's contentView()) then w's orderOut:(missing value)
    end repeat
end finishProgress

on runWithProgress(shellCmd, statusLabel, detailLabel)
    set progress total steps to -1
    set progress description to (my versionedTitle(statusLabel))
    set progress additional description to detailLabel
    try
        set outputText to do shell script shellCmd
    on error msg number errNum
        my finishProgress()
        error msg number errNum
    end try
    my finishProgress()
    return outputText
end runWithProgress

-- Wait locally for acknowledgement without a pending display dialog AppleEvent.
on showResult(headingText, reportBody)
    set resultAlert to current application's NSAlert's alloc()'s init()
    resultAlert's setMessageText:(my versionedTitle(headingText))
    resultAlert's setInformativeText:(reportBody as text)
    resultAlert's addButtonWithTitle:"OK"
    (current application's NSApplication's sharedApplication())'s activateIgnoringOtherApps:true
    resultAlert's runModal()
end showResult

on run
    try
        set picks to choose file with prompt ((my versionedTitle("Infuse Titles")) & "　音声タイトルを設定する MP4 または M4V を選択してください。") of type {"mp4", "m4v"} with multiple selections allowed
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
        set choice to button returned of (display dialog promptText with title (my versionedTitle("音声トラックの設定方法")) buttons {"キャンセル", "個別編集", "自動コピー"} default button 3 cancel button 1)
        if choice is "個別編集" then
            if (count of picks) > 1 then
                set editMode to button returned of (display dialog "最初の動画で設定したタイトルや言語を、全動画の同じ音声番号に適用できます。" & return & return & "音声の数や形式、チャンネル数、言語の並びが違う動画は除外します。音声の内容や役割の違いは判別できません。" with title (my versionedTitle("複数ファイルの編集")) buttons {"中止", "1本ずつ編集", "一括適用"} default button 3 cancel button 1)
                if editMode is "一括適用" then
                    try
                        my editMovie(baseCmd, POSIX path of (item 1 of picks), picks, false)
                    on error msg number errNum
                        if errNum is not -128 then my showResult("処理結果をご確認ください", msg)
                    end try
                    return
                end if
            end if
            repeat with itemRef in picks
                try
                    my editMovie(baseCmd, POSIX path of itemRef, {}, (count of picks) > 1)
                on error msg number errNum
                    if errNum is -128 then return
                    my showResult("編集できませんでした", msg)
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
    try
        set reportText to my runWithProgress(cmd, "音声トラック名をコピーしています", ((count of picks) as text) & " 件のファイルを順番に処理しています。")
        set heading to "処理が完了しました"
    on error messageText number errorCode
        if errorCode is -128 then return
        set reportText to messageText
        set heading to "処理結果をご確認ください"
    end try
    my showResult(heading, reportText)
end processMovies

on editMovie(baseCmd, filePath, batchFiles, allowSkip)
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
    set codes to {"", "jpn", "eng", "zho", "kor", "fra", "deu", "ita", "spa", "por", "rus", "tha", "fin", "und"}
    set languageIndexes to {}
    set edits to {}
    repeat with n from 1 to numTracks
        set initialVal to item (2 * n + 1) of rows
        set end of languageIndexes to 0
        if initialVal is "=" then
            set end of edits to ""
        else
            set end of edits to text 2 thru -1 of initialVal
        end if
    end repeat
    copy edits to originalTitles
    set syncOption to {0}
    repeat
        if not my editPanel(movieName, rows, edits, languageIndexes, allowSkip, syncOption) then return
        set cmd to baseCmd
        set recap to movieName & return
        repeat with i from 1 to numTracks
            set t to item i of edits
            considering case, diacriticals, punctuation, hyphens, white space
                if (item 1 of syncOption) is 0 and t is (item i of originalTitles) then set t to ""
            end considering
            set langCode to item ((item i of languageIndexes) + 1) of codes
            set cmd to cmd & " --set-title=" & quoted form of t & " --set-language=" & quoted form of langCode
            if t is "" then set t to "（未設定なら元の名前を使用）"
            if langCode is "" then set langCode to "変更なし"
            set recap to recap & return & "音声 " & i & "　" & t & "　言語 " & langCode
        end repeat
        if batchMode then
            set previewText to do shell script cmd & " --preview" & saveArgs
            set recap to recap & return & return & previewText
        end if
        set reply to button returned of (display dialog recap & return & return & "元の動画と同じフォルダに別名で保存します。" with title (my versionedTitle("タイトルと言語の確認")) buttons {"中止", "戻る", "保存"} default button 3 cancel button 1)
        if reply is "保存" then exit repeat
    end repeat
    if batchMode then
        set resultText to my runWithProgress(cmd & saveArgs, "各動画の音声タイトルを設定しています", "")
        my showResult("一括編集の結果", resultText)
        return
    end if
    set resultText to do shell script cmd & fileArg
    my showResult("編集結果", (last paragraph of resultText))
end editMovie

on labelAt(parentView, labelValue, x, y, w, boldFlag)
    set fieldObj to current application's NSTextField's labelWithString:labelValue
    fieldObj's setFrame:{{x, y}, {w, 20}}
    fieldObj's setLineBreakMode:5
    fieldObj's setToolTip:labelValue
    if boldFlag then
        fieldObj's setFont:(current application's NSFont's boldSystemFontOfSize:13)
    else
        fieldObj's setTextColor:(current application's NSColor's secondaryLabelColor())
        fieldObj's setFont:(current application's NSFont's systemFontOfSize:12)
    end if
    parentView's addSubview:fieldObj
end labelAt

on editPanel(movieName, rows, edits, languageIndexes, allowSkip, syncOption)
    set numTracks to count of edits
    set langLabels to {"変更なし", "日本語  ·  jpn", "英語  ·  eng", "中国語  ·  zho", "韓国語  ·  kor", "フランス語  ·  fra", "ドイツ語  ·  deu", "イタリア語  ·  ita", "スペイン語  ·  spa", "ポルトガル語  ·  por", "ロシア語  ·  rus", "タイ語  ·  tha", "フィンランド語  ·  fin", "未指定  ·  und"}
    set editAlert to current application's NSAlert's alloc()'s init()
    editAlert's setMessageText:(my versionedTitle("音声トラックの編集"))
    editAlert's setInformativeText:(movieName & return & "編集したタイトルは name・handler_name・©nam・titl に反映します。空欄の場合、タイトルが未設定なら元の name を使います。")
    editAlert's addButtonWithTitle:"確認へ"
    editAlert's addButtonWithTitle:"キャンセル"
    if allowSkip then editAlert's addButtonWithTitle:"この動画をスキップ"
    set fullHeight to 68 * numTracks
    set visibleHeight to 340
    if fullHeight < visibleHeight then set visibleHeight to fullHeight
    set panelView to current application's NSView's alloc()'s initWithFrame:{{0, 0}, {680, visibleHeight + 59}}
    my labelAt(panelView, "元の名前", 4, visibleHeight + 34, 150, true)
    my labelAt(panelView, "タイトル", 164, visibleHeight + 34, 242, true)
    my labelAt(panelView, "言語", 463, visibleHeight + 34, 170, true)
    set syncBox to current application's NSButton's checkboxWithTitle:"入力済みのタイトルも4項目に反映する（空欄を除く）" target:(missing value) action:(missing value)
    syncBox's setFrame:{{4, 2}, {650, 24}}
    syncBox's setState:(item 1 of syncOption)
    panelView's addSubview:syncBox
    set scrollBox to current application's NSScrollView's alloc()'s initWithFrame:{{0, 30}, {680, visibleHeight}}
    scrollBox's setHasVerticalScroller:true
    scrollBox's setAutohidesScrollers:true
    scrollBox's setDrawsBackground:false
    set contentView to current application's NSView's alloc()'s initWithFrame:{{0, 0}, {660, fullHeight}}
    set fields to {}
    set menus to {}
    repeat with n from 1 to numTracks
        set y to fullHeight - 68 * n
        set rowInfo to item (2 * n) of rows
        set splitPos to offset of "　元の名前　" in rowInfo
        set formatText to text 1 thru (splitPos - 1) of rowInfo
        set originalName to text (splitPos + 6) thru -1 of rowInfo
        my labelAt(contentView, formatText, 4, y + 39, 650, true)
        my labelAt(contentView, originalName, 4, y + 10, 148, false)
        set titleBox to current application's NSTextField's alloc()'s initWithFrame:{{164, y + 8}, {282, 25}}
        titleBox's setStringValue:(item n of edits)
        titleBox's setPlaceholderString:"未設定なら元の名前を使用"
        titleBox's setAccessibilityLabel:("音声 " & n & " のタイトル")
        titleBox's setUsesSingleLineMode:true
        contentView's addSubview:titleBox
        set end of fields to titleBox
        set langMenu to current application's NSPopUpButton's alloc()'s initWithFrame:{{460, y + 6}, {194, 29}} pullsDown:false
        langMenu's addItemsWithTitles:langLabels
        langMenu's selectItemAtIndex:(item n of languageIndexes)
        langMenu's setAccessibilityLabel:("音声 " & n & " の言語")
        contentView's addSubview:langMenu
        set end of menus to langMenu
    end repeat
    scrollBox's setDocumentView:contentView
    panelView's addSubview:scrollBox
    editAlert's setAccessoryView:panelView
    set formWindow to editAlert's |window|()
    formWindow's setInitialFirstResponder:(item 1 of fields)
    contentView's scrollPoint:{0, fullHeight - visibleHeight}
    (current application's NSApplication's sharedApplication())'s activateIgnoringOtherApps:true
    set answerCode to (editAlert's runModal()) as integer
    if answerCode is 1001 then error number -128
    if answerCode is not 1000 then return false
    set item 1 of syncOption to (syncBox's state()) as integer
    repeat with n from 1 to numTracks
        set item n of edits to ((item n of fields)'s stringValue()) as text
        set item n of languageIndexes to ((item n of menus)'s indexOfSelectedItem()) as integer
    end repeat
    return true
end editPanel
