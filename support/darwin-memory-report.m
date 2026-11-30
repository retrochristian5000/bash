/* Optional Darwin process-memory diagnostic for GNU Bash.
   SPDX-License-Identifier: GPL-3.0-or-later */

#import <Foundation/Foundation.h>
#include <errno.h>
#include <limits.h>
#include <libproc.h>
#include <stdio.h>
#include <stdlib.h>
#include <sys/resource.h>
#include <unistd.h>

int
main (int argc, char **argv)
{
  pid_t pid = getppid ();
  struct rusage_info_v2 usage = {0};

  if (argc > 2)
    {
      fprintf (stderr, "usage: darwin-memory-report [pid]\n");
      return 2;
    }
  if (argc == 2)
    {
      char *end;
      long value;
      errno = 0;
      value = strtol (argv[1], &end, 10);
      if (errno || end == argv[1] || *end || value <= 0 || value > INT_MAX)
        {
          fprintf (stderr, "invalid process ID\n");
          return 2;
        }
      pid = (pid_t)value;
    }

  if (proc_pid_rusage (pid, RUSAGE_INFO_V2, (rusage_info_t *)&usage) != 0)
    {
      perror ("proc_pid_rusage");
      return 1;
    }

  @autoreleasepool
    {
      NSDictionary *report = @{
        @"pid": @(pid),
        @"resident_bytes": @(usage.ri_resident_size),
        @"physical_footprint_bytes": @(usage.ri_phys_footprint),
        @"host_memory_bytes": @([NSProcessInfo processInfo].physicalMemory)
      };
      NSError *error = nil;
      NSData *data = [NSJSONSerialization dataWithJSONObject:report
                                                      options:0 error:&error];
      if (data == nil)
        {
          fprintf (stderr, "could not serialize memory report\n");
          return 1;
        }
      if (fwrite (data.bytes, 1, data.length, stdout) != data.length ||
          fputc ('\n', stdout) == EOF || fflush (stdout) != 0)
        {
          perror ("write memory report");
          return 1;
        }
    }
  return 0;
}
