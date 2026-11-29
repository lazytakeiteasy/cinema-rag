/* =====================================================================
   03_app_user.sql - Tài khoản SQL cho ứng dụng (quyền tối thiểu)
   Ứng dụng chỉ được: đọc danh mục/view, ghi Bookings/Tickets/Payments,
   thêm Screenings và chạy usp_ExpireHolds. Không được sửa/xóa Users.
   ĐỔI MẬT KHẨU trước khi dùng thật.
   ===================================================================== */
USE master;
GO
IF NOT EXISTS (SELECT 1 FROM sys.server_principals WHERE name = N'cinema_app')
    CREATE LOGIN cinema_app WITH PASSWORD = N'Doi-Mat-Khau-Nay-123!', CHECK_POLICY = ON;
GO
USE CinemaDB;
GO
IF NOT EXISTS (SELECT 1 FROM sys.database_principals WHERE name = N'cinema_app')
    CREATE USER cinema_app FOR LOGIN cinema_app;
GO
-- Chỉ đọc
GRANT SELECT ON dbo.vw_SeatState             TO cinema_app;
GRANT SELECT ON dbo.vw_ScreeningAvailability TO cinema_app;
GRANT SELECT ON dbo.vw_BookingDetail         TO cinema_app;
GRANT SELECT ON dbo.Movies      TO cinema_app;
GRANT SELECT ON dbo.Genres      TO cinema_app;
GRANT SELECT ON dbo.MovieGenres TO cinema_app;
GRANT SELECT ON dbo.Rooms       TO cinema_app;
GRANT SELECT ON dbo.Seats       TO cinema_app;
GRANT SELECT ON dbo.Users       TO cinema_app;   -- để kiểm tra đăng nhập
-- Đặt vé
GRANT SELECT, INSERT, UPDATE ON dbo.Bookings TO cinema_app;
GRANT SELECT, INSERT, UPDATE ON dbo.Tickets  TO cinema_app;
GRANT SELECT, INSERT         ON dbo.Payments TO cinema_app;
-- Admin tạo suất chiếu
GRANT SELECT, INSERT         ON dbo.Screenings TO cinema_app;
GRANT EXECUTE ON dbo.usp_ExpireHolds TO cinema_app;
GO
