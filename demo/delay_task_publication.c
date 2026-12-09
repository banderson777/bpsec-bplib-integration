/* Linux-only native startup test. Delay the creator after pthread_create
 * succeeds but before OS_TaskCreate can publish CLA Out 1's reserved OSAL ID.
 * The child and all other threads execute normally. Never link into the node. */
#define _GNU_SOURCE
#include <dlfcn.h>
#include <errno.h>
#include <execinfo.h>
#include <pthread.h>
#include <stdio.h>
#include <stdlib.h>
#include <string.h>
#include <time.h>

/** Identify the second worker created by the BPNode CLA output task factory. */
static int is_second_output_worker(void)
{
    static unsigned int output_workers; /* Only BPNode's application main calls this factory. */
    void *frames[32];
    int count = backtrace(frames, 32);
    for (int i = 0; i < count; ++i)
    {
        Dl_info info;
        if (dladdr(frames[i], &info) && info.dli_sname &&
            strcmp(info.dli_sname, "BPNode_ClaOutCreateTasks") == 0)
        {
            return ++output_workers == 2;
        }
    }
    return 0;
}

/** Forward real thread creation, then delay just the selected creator for 500 ms. */
int pthread_create(pthread_t *thread, const pthread_attr_t *attr,
                   void *(*entry)(void *), void *arg)
{
    int (*create)(pthread_t *, const pthread_attr_t *, void *(*)(void *), void *);
    create = dlsym(RTLD_NEXT, "pthread_create");
    if (create == NULL)
    {
        fputs("startup regression: could not resolve pthread_create\n", stderr);
        abort();
    }
    int selected = is_second_output_worker();
    int status = create(thread, attr, entry, arg);
    if (selected && status == 0)
    {
        struct timespec delay = {.tv_sec = 0, .tv_nsec = 500000000L};
        fputs("startup regression: holding CLA Out 1 publication\n", stderr);
        while (nanosleep(&delay, &delay) == -1 && errno == EINTR) {}
    }
    return status;
}
