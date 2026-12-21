# 設備点検台帳

リポジトリ直下から実行します。

```sh
cd app
python3 -m pip install -r requirements.txt
export SECRET_KEY="$(python3 -c 'import secrets; print(secrets.token_hex(32))')"
export APP_VERSION=local
python3 app.py
```

http://127.0.0.1:8080/ を開きます。admin は管理者、staff1 と staff2 は担当者です。
パスワードを環境変数に設定しない場合、起動ごとに生成して端末に表示します。
端末を会議で共有しないでください。SECRET_KEY は起動に必須です。鍵を変更すると再ログインが必要です。
ログイン不要の GET /ping は status に ok、version に APP_VERSION の値（未設定なら null）を返します。
記録と写真は app/inspections.db に残ります。

担当者で「点検を登録」から写真を選んで保存し、ログアウトします。
別の担当者では記録が見えず、admin では写真を含めて閲覧できます。

## メール

.env.example は変数名の見本です。ファイルは自動で読み込みません。
起動前に SMTP_HOST、SMTP_PORT（既定587）、MAIL_FROM、ADMIN_EMAIL を環境変数に設定します。
認証が必要な場合は SMTP_USER と SMTP_PASSWORD も設定してください。STARTTLS が必要です。
異常として保存するたび、設備名・点検日・担当者・結果・所見を送ります。
未送信の場合は設定を確認し、必要なら再起動後、admin で対象記録を開き「再送する」を押します。
保留対象は現在の記録です。正常・要注意への変更や削除で保留は解除されます。
