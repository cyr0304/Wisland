using System;
using System.IO;
using System.Runtime.InteropServices;

[assembly: DefaultDllImportSearchPaths(DllImportSearchPath.System32)]

namespace CodexTokenMeter
{
    internal sealed class CompressedRollout : IDisposable
    {
        private const string ArchiveLibrary = "archiveint.dll";
        private IntPtr archive;
        private bool empty;

        public CompressedRollout(string path, int bufferSize)
        {
            try
            {
                archive = archive_read_new();
                if (archive == IntPtr.Zero) throw new IOException("Cannot allocate a compressed rollout reader.");
                Check(archive_read_support_filter_zstd(archive));
                Check(archive_read_support_format_raw(archive));
                Check(archive_read_support_format_empty(archive));
                Check(archive_read_open_filename_w(archive, path, new UIntPtr((uint)bufferSize)));
                IntPtr entry;
                int header = archive_read_next_header(archive, out entry);
                Check(header);
                empty = header == 1;
            }
            catch
            {
                Dispose();
                throw;
            }
        }

        public int Read(byte[] buffer, int count)
        {
            if (empty) return 0;
            long read = archive_read_data(archive, buffer, new UIntPtr((uint)count)).ToInt64();
            if (read < 0) throw new IOException("Cannot decompress a Codex rollout.");
            return (int)read;
        }

        private static void Check(int status)
        {
            if (status < 0) throw new IOException("Cannot open a compressed Codex rollout.");
        }

        public void Dispose()
        {
            if (archive == IntPtr.Zero) return;
            archive_read_free(archive);
            archive = IntPtr.Zero;
        }

        [DllImport(ArchiveLibrary, CallingConvention = CallingConvention.Cdecl)]
        private static extern IntPtr archive_read_new();

        [DllImport(ArchiveLibrary, CallingConvention = CallingConvention.Cdecl)]
        private static extern int archive_read_support_filter_zstd(IntPtr handle);

        [DllImport(ArchiveLibrary, CallingConvention = CallingConvention.Cdecl)]
        private static extern int archive_read_support_format_raw(IntPtr handle);

        [DllImport(ArchiveLibrary, CallingConvention = CallingConvention.Cdecl)]
        private static extern int archive_read_support_format_empty(IntPtr handle);

        [DllImport(ArchiveLibrary, CallingConvention = CallingConvention.Cdecl, CharSet = CharSet.Unicode, ExactSpelling = true)]
        private static extern int archive_read_open_filename_w(IntPtr handle, string path, UIntPtr blockSize);

        [DllImport(ArchiveLibrary, CallingConvention = CallingConvention.Cdecl)]
        private static extern int archive_read_next_header(IntPtr handle, out IntPtr entry);

        [DllImport(ArchiveLibrary, CallingConvention = CallingConvention.Cdecl)]
        private static extern IntPtr archive_read_data(IntPtr handle, [Out] byte[] buffer, UIntPtr length);

        [DllImport(ArchiveLibrary, CallingConvention = CallingConvention.Cdecl)]
        private static extern int archive_read_free(IntPtr handle);
    }
}
