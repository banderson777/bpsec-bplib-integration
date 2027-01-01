/* SPDX-License-Identifier: Apache-2.0 */
/* Reuse the synthetic bundle factory, SQL row oracle and custody/queue
 * observers. Do not compile any storage implementation into this caller. */
#include "storage_fixture.inc"

/** Configure a local group of two where supported. An invalid replacement
 * must leave both live settings unchanged. Fixed-size targets retain one. */
static void configure(void)
{
#ifdef BPLIB_STOR_HOST_GROUPS
    BPLib_BundleCache_t *cache = &instance.BundleStorage;
    assert(BPLib_STOR_ConfigureGroups(NULL) == BPLIB_STOR_PARAM_ERR);
    assert(setenv("BPLIB_SQL_ADMIT_GROUP", "2", 1) == 0);
    assert(setenv("BPLIB_SQL_RELEASE_GROUP", "8", 1) == 0);
    assert(BPLib_STOR_ConfigureGroups(cache) == BPLIB_SUCCESS);
    const char *bad[] = {"0", "-1", "+1", "65", "2x", "", "999999999999999999999999"};
    for (size_t i = 0; i < sizeof(bad)/sizeof(*bad); ++i)
    {
        assert(setenv("BPLIB_SQL_ADMIT_GROUP", bad[i], 1) == 0);
        assert(BPLib_STOR_ConfigureGroups(cache) == BPLIB_STOR_PARAM_ERR);
        assert(cache->LocalGroup == 2 && cache->ReleaseGroup == 8);
    }
    assert(setenv("BPLIB_SQL_ADMIT_GROUP", "1", 1) == 0);
    assert(setenv("BPLIB_SQL_RELEASE_GROUP", "101", 1) == 0);
    assert(BPLib_STOR_ConfigureGroups(cache) == BPLIB_STOR_PARAM_ERR);
    assert(cache->LocalGroup == 2 && cache->ReleaseGroup == 8);
#endif
}

/** Force a deferred constraint error at COMMIT, then replay the same IDs.
 * The first attempt must leave no rows, acceptance, outgoing work or owners. */
static void attempt(bool fail, bool force)
{
    accepted = refused = freed = pushed = 0;
    expected_rows = BPLIB_STOR_INSERTBATCHSIZE == 1 || force ? 1 : 2;
    BPLib_Status_t status = BPLIB_SUCCESS;
    for (int n = 1; n <= expected_rows; ++n)
    {
        BPLib_Bundle_t *bundle = make_bundle((unsigned)n);
        bundle->Meta.LocalBundle = true;
        status = BPLib_STOR_StoreBundle(&instance, bundle);
        if (n < expected_rows || (force && BPLIB_STOR_INSERTBATCHSIZE > 1))
        {
            assert(status == BPLIB_SUCCESS && rows() == 0 && !accepted && !pushed && !refused);
        }
    }
    if (force && BPLIB_STOR_INSERTBATCHSIZE > 1)
        status = BPLib_STOR_FlushPending(&instance);
    assert(instance.BundleStorage.InsertBatchSize == 0);
    assert(sqlite3_get_autocommit(instance.BundleStorage.db));
    if (fail)
    {
        assert(status != BPLIB_SUCCESS && rows() == 0 && !accepted && !pushed);
        assert(refused == (unsigned)expected_rows && freed == refused);
        assert(!instance.BundleStorage.BundleCountStored && !instance.BundleStorage.BytesStorageInUse);
        return;
    }
    assert(status == BPLIB_SUCCESS && rows() == expected_rows && !refused);
    assert(accepted == (unsigned)expected_rows && pushed == accepted);
    for (unsigned i = 0; i < pushed; ++i)
    {
        assert(BPLib_STOR_CompleteEgress(&instance, outgoing[i]->EgressTicket, true) == BPLIB_SUCCESS);
        BPLib_MEM_BundleFree(&instance.pool, outgoing[i]);
    }
    assert(freed == pushed);
}

/** Use the linked profile's actual group limits and flush entry point. */
int main(int argc, char **argv)
{
    assert(argc == 2 && (!strcmp(argv[1], "fill") || !strcmp(argv[1], "flush")));
    bool flush = !strcmp(argv[1], "flush");
    assert(BPLib_SQL_Init(&instance, ":memory:") == BPLIB_SUCCESS);
    assert(!pthread_mutex_init(&instance.BundleStorage.lock, NULL));
    configure();
    sqlite3 *db = instance.BundleStorage.db;
    assert(sqlite3_exec(db,
        "CREATE TABLE parent(id INTEGER PRIMARY KEY);"
        "CREATE TABLE child(id INTEGER REFERENCES parent(id) DEFERRABLE INITIALLY DEFERRED);"
        "CREATE TRIGGER fail_commit AFTER INSERT ON bundle_data BEGIN INSERT INTO child VALUES(1); END;",
        NULL, NULL, NULL) == SQLITE_OK);
    attempt(true, flush);
    assert(sqlite3_exec(db, "DROP TRIGGER fail_commit;", NULL, NULL, NULL) == SQLITE_OK);
    attempt(false, flush);
    assert(BPLib_STOR_FlushPending(&instance) == BPLIB_SUCCESS);
    assert(sqlite3_next_stmt(db, NULL) == NULL && sqlite3_close(db) == SQLITE_OK);
    assert(!pthread_mutex_destroy(&instance.BundleStorage.lock));
    return 0;
}
