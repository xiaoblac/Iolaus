/*
 * Smoke test for schedule enforcement.
 *
 * Thread A starts first and would run first; the schedule makes it wait at
 * user:a (sleeping) until B passes user:b, and at smoke:getppid-rcu
 * (spinning, inside an RCU read-side section) until B passes user:b2.
 * Afterwards the main thread triggers a leak and a use-after-free in
 * getppid for the oracle.
 */
#include <pthread.h>
#include <stdio.h>
#include <sys/prctl.h>
#include <sys/syscall.h>
#include <unistd.h>

#include "iolaus_user.h"

static void *thread_a(void *arg)
{
	prctl(PR_SET_NAME, "iolaus-a");
	iolaus_point("user:a");
	syscall(SYS_getppid);
	return NULL;
}

static void *thread_b(void *arg)
{
	prctl(PR_SET_NAME, "iolaus-b");
	usleep(200 * 1000);
	iolaus_point("user:b");
	usleep(100 * 1000);
	iolaus_point("user:b2");
	return NULL;
}

int main(void)
{
	pthread_t a, b;

	pthread_create(&a, NULL, thread_a, NULL);
	pthread_create(&b, NULL, thread_b, NULL);
	pthread_join(a, NULL);
	pthread_join(b, NULL);

	prctl(PR_SET_NAME, "iolaus-leak");
	syscall(SYS_getppid);
	prctl(PR_SET_NAME, "iolaus-uaf");
	syscall(SYS_getppid);
	printf("done\n");
	return 0;
}
