/*
 * User-space side of Iolaus schedule points, for trigger programs.
 *
 * iolaus_point("name") makes the calling thread reach the named point, so
 * user-space actions can be ordered against kernel points in a schedule.
 * iolaus_point_obj("name", key) does the same and records key as the
 * object, so that a trace can put the event in the right per-object slice
 * (use the key a kernel point of the same object would have, or any
 * nonzero number that identifies the instance).
 */
#ifndef IOLAUS_USER_H
#define IOLAUS_USER_H

#include <fcntl.h>
#include <stdio.h>
#include <string.h>
#include <unistd.h>

static inline int iolaus_point_obj(const char *name, unsigned long key)
{
	char buf[160];
	int fd = open("/sys/kernel/debug/iolaus/point", O_WRONLY);
	ssize_t n;

	if (fd < 0)
		return -1;
	snprintf(buf, sizeof(buf), "%s %lx", name, key);
	n = write(fd, buf, strlen(buf));
	close(fd);
	return n < 0 ? -1 : 0;
}

static inline int iolaus_point(const char *name)
{
	return iolaus_point_obj(name, 0);
}

#endif
