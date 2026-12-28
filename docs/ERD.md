# Data model (ERD)

(In DynamoDB, every `item_key` below is the table's partition key, `pk`.)

Everything the system stores or refers to, and how it connects. DynamoDB has no foreign keys: each line is a link the **code** (or an Alexa routine) follows.

**Reading the lines:** `||` exactly one, `o|` zero or one, `o{` zero or more, `|{` one or more. A solid line means the row is identified by, or lives under, the other one; a dotted line is a looser reference.

```mermaid
erDiagram
    PRAYER_TIMES ||--|{ PRAYER : "lists 5"
    PRAYER ||--o{ PRAYER_SCHEDULE : "scheduled daily"
    PRAYER_SCHEDULE ||..o| LAST_TRIGGER : "fires, overwrites"
    PRAYER }o..|| SENSOR : "opens"
    PRAYER ||..o| APP_SETTINGS : "may be muted in"
    PRAYER ||..|{ RECORDING : "plays"
    ALEXA_TOKENS ||..o{ SENSOR : "authorise reports for"
    SKILL_CREDENTIALS ||..o| ALEXA_TOKENS : "refresh"
    LWA_CLIENT ||..o{ SKILL_CREDENTIALS : "account linking"
    SENSOR ||--o{ ROUTINE : "starts"
    ROUTINE }o--|| SPEAKER : "runs on"
    SPEAKER ||--o{ DELIVERY : "asked for azan"
    PRAYER ||--o{ DELIVERY : "delivered as"
    RECORDING ||..o{ DELIVERY : "sent in"
    DELIVERY }o..o| HISTORY : "summarised in"
    APP_SETTINGS ||..o{ SPEAKER : "names"
    APP_AUTH ||..o{ APP_SESSION : "signs"
    LOGIN_ATTEMPTS |o..|| APP_AUTH : "locks sign-in to"

    PRAYER {
        string name PK "Fajr, Dhuhr, Asr, Maghrib, Isha (in code)"
        string sensor_id FK "fajr-trigger or azan-trigger"
    }
    PRAYER_TIMES {
        string item_key PK "times#date (App table)"
        json times "prayer to local time, from Aladhan"
        int ttl "deleted about 3 days later"
    }
    PRAYER_SCHEDULE {
        string name PK "azan-YYYYMMDD-prayer (EventBridge)"
        string prayer FK
        datetime scheduled_for "deleted after it runs"
        string timezone
    }
    SENSOR {
        string item_key PK "sensor#id (State table)"
        string state "DETECTED or NOT_DETECTED"
        int updated_at
    }
    LAST_TRIGGER {
        string item_key PK "last_trigger (State table, one row)"
        string prayer FK
        int at
        bool test_sound "ping instead of azan"
        int test_until "test mode ends"
        int stopped_at "Stop pressed"
    }
    ALEXA_TOKENS {
        string item_key PK "tokens (State table, one row)"
        string access_token "secret"
        string refresh_token "secret"
        int expires_at
        int updated_at
    }
    SKILL_CREDENTIALS {
        string name PK "skill/client_id and client_secret (SSM)"
        string value "encrypted"
    }
    LWA_CLIENT {
        string name PK "lwa/client_id and client_secret (SSM)"
        string value "encrypted"
    }
    RECORDING {
        string key PK "fajr, azan1, azan2, test .mp3 (S3)"
        binary audio "under 240 s"
    }
    ROUTINE {
        string name PK "kept in the Alexa app"
        string sensor_id FK "Azan, Fajr or Azan Stop"
        string speaker FK "Hear Alexa from"
        string phrase "ask halifax azan to ..."
    }
    SPEAKER {
        string id PK "8-character tag of the Alexa device ID"
    }
    DELIVERY {
        datetime at PK "from CloudWatch Logs, kept 14 days"
        string prayer FK
        string speaker FK
    }
    HISTORY {
        string item_key PK "history (App table, one row)"
        json days "last 6 finished days, by prayer"
    }
    APP_SETTINGS {
        string item_key PK "settings (App table, one row)"
        bool mute_PRAYER FK "one field per prayer"
        string name_SPEAKER FK "one field per speaker"
    }
    APP_AUTH {
        string name PK "app/auth (SSM, encrypted)"
        string hash "salted passcode hash"
        string salt
        int iterations
        string session_key
    }
    APP_SESSION {
        string cookie PK "on the phone only"
        int expires "180 days"
        string signature FK "made with session_key"
    }
    LOGIN_ATTEMPTS {
        string item_key PK "login (App table, one row)"
        int window "15-minute block"
        int count "locked at 10"
    }
```

![Data model](erd.png)

## Where each one lives

| Place | Entities |
|---|---|
| DynamoDB **State table** (what the azan needs) | `SENSOR`, `LAST_TRIGGER`, `ALEXA_TOKENS` |
| DynamoDB **App table** (what the phone app needs) | `APP_SETTINGS`, `PRAYER_TIMES`, `HISTORY`, `LOGIN_ATTEMPTS` |
| SSM Parameter Store (encrypted) | `SKILL_CREDENTIALS`, `LWA_CLIENT`, `APP_AUTH` |
| EventBridge Scheduler | `PRAYER_SCHEDULE` |
| S3 | `RECORDING` |
| CloudWatch Logs | `DELIVERY` |
| Amazon's side (Alexa app) | `ROUTINE`, `SPEAKER` |
| The phone | `APP_SESSION` |
| Code (`config.py`) | `PRAYER` |

Rebuild `erd.png` after editing the diagram: `scripts/build_erd.sh`.
