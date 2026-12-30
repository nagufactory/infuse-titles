# Infuse Titles

HandBrakeで作ったMP4・M4Vの音声トラックに、Infuseで表示できるタイトル（`trak/udta/©nam`）を設定します。映像・音声は再エンコードせず、元ファイルと同じ場所に別名で保存します。

## Macアプリを作る

macOSでPython 3.9以降を使用します。一括適用にはFFmpegに含まれるffprobeが必要です。アプリは /opt/homebrew/bin、/usr/local/bin、/usr/bin、/bin の順にコマンドを探します。

```sh
python3 build.py
open build
```

生成された **Infuse Titles.app** に動画をドロップするか、ダブルクリックして動画を選びます。アプリはローカル用のアドホック署名です。

- **自動コピー** は各音声の name を ©nam にコピーします。空の名前、設定済みの同じタイトル、既存の出力先はスキップします。
- **個別編集** は音声ごとにタイトルを指定します。空欄は変更しません。
- **個別編集 → 一括適用** は先頭の動画で入力した内容を同じ音声番号に適用します。音声数、コーデック、チャンネル数、言語の並びが異なる動画は除外します。同じ形式の主音声と副音声は区別できないため、事前に順番を確認してください。

出力例は `movie.infuse.mp4` です。個別編集と一括適用では同名ファイルがあれば `movie.infuse-2.mp4` のように連番を付けます。通常の非フラグメントMP4が対象です。

## ターミナルで使う

```sh
# 確認のみ
python3 infuse_title.py --list movie.mp4
# 全音声の名前を自動コピー
python3 infuse_title.py movie.mp4 "movie 2.mp4"
# 音声だけを1から数えて指定
python3 infuse_title.py --track 2 --title "副音声" movie.mp4
```

## 開発

`editor.applescript` がMacの操作画面、`infuse_title.py` がアプリとCLIの共通処理です。変更後は再ビルドしてください。生成物や動画はGitの管理対象外です。

```sh
# ffmpeg と ffprobe を使い、一時フォルダで無音のテスト動画を生成します
python3 -m unittest -v
python3 build.py
```
