#include "can_stats.h"

#include <inttypes.h>
#include <stdio.h>
#include <stddef.h>

// На шине D4 ожидается заметно меньше уникальных ID, запас на всякий случай.
#define CAN_STATS_MAX_IDS 512

typedef struct {
    uint32_t id;
    bool extd;
    uint32_t count_total;
    uint32_t count_since_report;
} can_stats_entry_t;

static can_stats_entry_t s_table[CAN_STATS_MAX_IDS];
static size_t s_table_len = 0;
static bool s_table_overflowed = false;
static uint32_t s_frames_since_report = 0;

static can_stats_entry_t *find_or_add(uint32_t id, bool extd) {
    for (size_t i = 0; i < s_table_len; i++) {
        if (s_table[i].id == id && s_table[i].extd == extd) {
            return &s_table[i];
        }
    }
    if (s_table_len >= CAN_STATS_MAX_IDS) {
        if (!s_table_overflowed) {
            s_table_overflowed = true;
            printf("# stats: id table full (%d), new IDs not tracked\n", CAN_STATS_MAX_IDS);
        }
        return NULL;
    }
    can_stats_entry_t *e = &s_table[s_table_len++];
    e->id = id;
    e->extd = extd;
    e->count_total = 0;
    e->count_since_report = 0;
    return e;
}

void can_stats_record(const twai_message_t *msg) {
    s_frames_since_report++;
    can_stats_entry_t *e = find_or_add(msg->identifier, msg->extd);
    if (e != NULL) {
        e->count_total++;
        e->count_since_report++;
    }
}

void can_stats_report(uint32_t elapsed_ms) {
    float elapsed_s = elapsed_ms / 1000.0f;
    float fps = elapsed_ms > 0 ? s_frames_since_report * 1000.0f / elapsed_ms : 0.0f;

    printf("# stats: %u frames in %.2fs (%.1f fps), %u unique IDs%s\n",
           (unsigned)s_frames_since_report, elapsed_s, fps, (unsigned)s_table_len,
           s_table_overflowed ? ", TABLE FULL" : "");

    for (size_t i = 0; i < s_table_len; i++) {
        can_stats_entry_t *e = &s_table[i];
        if (e->count_since_report == 0) {
            continue;
        }
        printf("#   %s%0*" PRIX32 ": +%u (total %u)\n",
               e->extd ? "x" : "", e->extd ? 8 : 3, e->id,
               (unsigned)e->count_since_report, (unsigned)e->count_total);
        e->count_since_report = 0;
    }

    s_frames_since_report = 0;
}
