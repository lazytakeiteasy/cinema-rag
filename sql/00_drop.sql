/* 00_drop.sql - XÓA HẲN CSDL CinemaDB để tạo lại từ đầu (mất toàn bộ dữ liệu). */
USE master;
GO
IF DB_ID(N'CinemaDB') IS NOT NULL
BEGIN
    ALTER DATABASE CinemaDB SET SINGLE_USER WITH ROLLBACK IMMEDIATE;
    DROP DATABASE CinemaDB;
END
GO
