/*
 * User-space side of Iolaus schedule points, for trigger programs.
 *
 * iolaus_point("name") makes the calling thread reach the named point, so
 * user-space actions can be ordered against kernel points in a schedule.
 */
#ifndef IOLAUS_USER_H
#define IOLAUS_USER_H

#include <fcntl.h>
#include <string.h>
#include <unistd.h>

static inline int iolaus_point(const char *name)
{
	int fd = open("/sys/kernel/debug/iolaus/point", O_WRONLY);
	ssize_t n;

	if (fd < 0)
		return -1;
	n = write(fd, name, strlen(name));
	close(fd);
	return n < 0 ? -1 : 0;
}

#endif
