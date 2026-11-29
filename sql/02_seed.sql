/* =====================================================================
   02_seed.sql - Dữ liệu mẫu để thử chatbot (phim/tên là hư cấu)
   Suất chiếu được tạo cho 3 ngày tính từ lúc chạy script.
   ===================================================================== */
USE CinemaDB;
GO
SET NOCOUNT ON;
GO

/* ---- Người dùng: admin01 và user1..user100 ----
   PasswordHash = N'!' nghĩa là CHƯA đặt mật khẩu (chưa đăng nhập được).
   Chạy:  python -m scripts.set_passwords  để đặt mật khẩu thật. */
INSERT INTO dbo.Users (Username, PasswordHash, FullName, [Role])
VALUES (N'admin01', N'!', N'Quản trị viên', 'ADMIN');

INSERT INTO dbo.Users (Username, PasswordHash, FullName, [Role])
SELECT N'user' + CAST(n AS NVARCHAR(3)), N'!', N'Người dùng ' + CAST(n AS NVARCHAR(3)), 'CUSTOMER'
FROM (SELECT TOP (100) ROW_NUMBER() OVER (ORDER BY (SELECT NULL)) AS n
      FROM sys.all_objects a CROSS JOIN sys.all_objects b) v;
GO

/* ---- Thể loại ---- */
INSERT INTO dbo.Genres (GenreName) VALUES
(N'Hành động'), (N'Hài'), (N'Kinh dị'), (N'Tình cảm'),
(N'Hoạt hình'), (N'Khoa học viễn tưởng'), (N'Phiêu lưu'), (N'Tâm lý');
GO

/* ---- Phim ---- */
INSERT INTO dbo.Movies (Title, [Description], DurationMinutes, ReleaseDate, AgeRating, [Language], [Status]) VALUES
(N'Thành Phố Không Ngủ',
 N'Một thám tử cảnh sát phải lần theo chuỗi vụ cướp bí ẩn chỉ xảy ra vào đúng nửa đêm. Càng điều tra, anh càng nghi ngờ kẻ đứng sau chính là người trong đội của mình. Phim có nhiều cảnh rượt đuổi và nhịp độ nhanh.',
 128, DATEADD(DAY, -14, CAST(SYSDATETIME() AS DATE)), 'T16', N'Tiếng Anh - phụ đề tiếng Việt', 'NOW_SHOWING'),
(N'Hành Trình Về Phía Gió',
 N'Ba anh em nhỏ băng qua miền cao nguyên để đưa chiếc diều của ông nội về nơi nó được làm ra. Một bộ phim phiêu lưu ấm áp về tình thân, phù hợp cho cả gia đình xem cùng nhau.',
 118, DATEADD(DAY, -10, CAST(SYSDATETIME() AS DATE)), 'P', N'Tiếng Việt', 'NOW_SHOWING'),
(N'Cuối Tuần Của Bố',
 N'Người bố bận rộn bất ngờ phải một mình trông ba đứa con trong một cuối tuần. Hàng loạt tình huống dở khóc dở cười xảy ra, nhưng cũng giúp ông hiểu con hơn. Phim hài nhẹ nhàng, nhiều tiếng cười.',
 102, DATEADD(DAY, -7, CAST(SYSDATETIME() AS DATE)), 'P', N'Tiếng Việt', 'NOW_SHOWING'),
(N'Căn Phòng Số 13',
 N'Nhóm bạn thuê một nhà nghỉ cũ để chụp ảnh và phát hiện căn phòng số 13 không có trong sơ đồ của chủ nhà. Phim kinh dị có nhiều cảnh giật mình và không khí u ám kéo dài.',
 97, DATEADD(DAY, -5, CAST(SYSDATETIME() AS DATE)), 'T18', N'Tiếng Việt', 'NOW_SHOWING'),
(N'Vương Quốc Mây',
 N'Cô bé Mi sống trên một hòn đảo bay giữa tầng mây và quyết tâm tìm lại những đám mây đã biến mất. Phim hoạt hình nhiều màu sắc, thích hợp cho trẻ em và phụ huynh.',
 95, DATEADD(DAY, -3, CAST(SYSDATETIME() AS DATE)), 'P', N'Lồng tiếng Việt', 'NOW_SHOWING'),
(N'Tín Hiệu Từ Sao Hỏa',
 N'Năm 2087, một tín hiệu lạ phát ra từ trạm thám hiểm đã bị bỏ hoang trên Sao Hỏa. Đội cứu hộ cử đi và phát hiện trạm vẫn còn người sống. Phim khoa học viễn tưởng với hiệu ứng hình ảnh lớn, nên xem ở phòng IMAX.',
 135, DATEADD(DAY, -2, CAST(SYSDATETIME() AS DATE)), 'T13', N'Tiếng Anh - phụ đề tiếng Việt', 'NOW_SHOWING'),
(N'Mùa Hoa Anh Đào Muộn',
 N'Hai người xa lạ gặp nhau trong chuyến tàu đêm về miền quê Nhật Bản và cùng nhớ lại mối tình dang dở từ nhiều năm trước. Phim tình cảm chậm rãi, nhiều cảm xúc.',
 110, DATEADD(DAY, -1, CAST(SYSDATETIME() AS DATE)), 'T13', N'Tiếng Nhật - phụ đề tiếng Việt', 'NOW_SHOWING'),
(N'Bóng Đêm Ngoại Ô',
 N'Một gia đình chuyển đến khu ngoại ô yên tĩnh, nơi mọi cửa sổ đều bị che kín sau 10 giờ tối. Phim kinh dị tâm lý sắp ra mắt.',
 104, DATEADD(DAY, 10, CAST(SYSDATETIME() AS DATE)), 'T16', N'Tiếng Việt', 'COMING_SOON'),
(N'Chuyến Tàu Cuối Cùng',
 N'Câu chuyện về những hành khách trên chuyến tàu đêm cuối cùng trước khi tuyến đường sắt đóng cửa. Phim đã ngừng chiếu.',
 112, DATEADD(DAY, -60, CAST(SYSDATETIME() AS DATE)), 'T13', N'Tiếng Việt', 'ENDED');
GO

INSERT INTO dbo.MovieGenres (MovieID, GenreID)
SELECT m.MovieID, g.GenreID
FROM (VALUES
    (N'Thành Phố Không Ngủ',     N'Hành động'),
    (N'Thành Phố Không Ngủ',     N'Tâm lý'),
    (N'Hành Trình Về Phía Gió',  N'Phiêu lưu'),
    (N'Cuối Tuần Của Bố',        N'Hài'),
    (N'Cuối Tuần Của Bố',        N'Tình cảm'),
    (N'Căn Phòng Số 13',         N'Kinh dị'),
    (N'Vương Quốc Mây',          N'Hoạt hình'),
    (N'Vương Quốc Mây',          N'Phiêu lưu'),
    (N'Tín Hiệu Từ Sao Hỏa',     N'Khoa học viễn tưởng'),
    (N'Mùa Hoa Anh Đào Muộn',    N'Tình cảm'),
    (N'Mùa Hoa Anh Đào Muộn',    N'Tâm lý'),
    (N'Bóng Đêm Ngoại Ô',        N'Kinh dị'),
    (N'Chuyến Tàu Cuối Cùng',    N'Tâm lý')
) v (Title, GenreName)
JOIN dbo.Movies m ON m.Title = v.Title
JOIN dbo.Genres g ON g.GenreName = v.GenreName;
GO

/* ---- 15 phòng chiếu P01-P15 (P09 đang bảo trì để có dữ liệu thử) ---- */
INSERT INTO dbo.Rooms (RoomName, RoomType, [Status])
SELECT N'P' + RIGHT('0' + CAST(n AS VARCHAR(2)), 2),
       CASE WHEN n BETWEEN 11 AND 13 THEN 'VIP' WHEN n >= 14 THEN 'IMAX' ELSE 'STANDARD' END,
       CASE WHEN n = 9 THEN 'MAINTENANCE' ELSE 'ACTIVE' END
FROM (VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10),(11),(12),(13),(14),(15)) v (n);
GO

/* ---- Ghế: mỗi phòng 10 hàng (A-J) x 10 ghế = 100 ghế; hàng I, J là ghế VIP ---- */
;WITH Hang (RowLabel) AS (
    SELECT CHAR(64 + n) FROM (VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10)) v (n)
), So (n) AS (
    SELECT n FROM (VALUES (1),(2),(3),(4),(5),(6),(7),(8),(9),(10)) v (n)
)
INSERT INTO dbo.Seats (RoomID, RowLabel, SeatNumber, SeatType, IsActive)
SELECT r.RoomID, h.RowLabel, s.n,
       CASE WHEN h.RowLabel IN ('I','J') THEN 'VIP' ELSE 'STANDARD' END, 1
FROM dbo.Rooms r CROSS JOIN Hang h CROSS JOIN So s;
GO

/* ---- Suất chiếu: 4 suất/ngày (10:00, 13:00, 16:00, 19:30) x 3 ngày ---- */
DECLARE @today DATETIME2(0) = CAST(CAST(SYSDATETIME() AS DATE) AS DATETIME2(0));
DECLARE @admin INT = (SELECT UserID FROM dbo.Users WHERE Username = N'admin01');

;WITH KeHoach (Title, RoomName) AS (
    SELECT * FROM (VALUES
        (N'Thành Phố Không Ngủ',    N'P01'), (N'Thành Phố Không Ngủ',    N'P02'), (N'Thành Phố Không Ngủ', N'P11'),
        (N'Hành Trình Về Phía Gió', N'P03'), (N'Hành Trình Về Phía Gió', N'P14'),
        (N'Cuối Tuần Của Bố',       N'P04'), (N'Cuối Tuần Của Bố',       N'P05'),
        (N'Căn Phòng Số 13',        N'P06'), (N'Căn Phòng Số 13',        N'P12'),
        (N'Vương Quốc Mây',         N'P07'), (N'Vương Quốc Mây',         N'P08'),
        (N'Tín Hiệu Từ Sao Hỏa',    N'P10'), (N'Tín Hiệu Từ Sao Hỏa',    N'P15'),
        (N'Mùa Hoa Anh Đào Muộn',   N'P13')
    ) v (Title, RoomName)
), KhungGio (Phut) AS (
    SELECT * FROM (VALUES (600), (780), (960), (1170)) v (p)
), Ngay (d) AS (
    SELECT * FROM (VALUES (0), (1), (2)) v (d)
)
INSERT INTO dbo.Screenings (MovieID, RoomID, StartTime, EndTime, BasePrice, [Status], CreatedBy)
SELECT m.MovieID, r.RoomID, st.StartTime,
       DATEADD(MINUTE, m.DurationMinutes, st.StartTime),
       CASE r.RoomType WHEN 'IMAX' THEN 160000 WHEN 'VIP' THEN 130000 ELSE 90000 END,
       'SCHEDULED', @admin
FROM KeHoach k
JOIN dbo.Movies m ON m.Title = k.Title
JOIN dbo.Rooms  r ON r.RoomName = k.RoomName
CROSS JOIN KhungGio g
CROSS JOIN Ngay n
CROSS APPLY (SELECT DATEADD(MINUTE, g.Phut, DATEADD(DAY, n.d, @today)) AS StartTime) st;
GO

/* ---- Vài đơn đặt vé mẫu để số ghế trống không phải lúc nào cũng đầy ---- */
DECLARE @today DATETIME2(0) = CAST(CAST(SYSDATETIME() AS DATE) AS DATETIME2(0));
DECLARE @u1 INT = (SELECT UserID FROM dbo.Users WHERE Username = N'user1');
DECLARE @u2 INT = (SELECT UserID FROM dbo.Users WHERE Username = N'user2');

-- X: "Thành Phố Không Ngủ", P01, ngày mai 19:30
DECLARE @sx INT = (
    SELECT sc.ScreeningID FROM dbo.Screenings sc
    JOIN dbo.Rooms r ON r.RoomID = sc.RoomID
    WHERE r.RoomName = N'P01' AND sc.StartTime = DATEADD(MINUTE, 1170, DATEADD(DAY, 1, @today)));
-- Y: "Vương Quốc Mây", P07, ngày mai 16:00 (gần hết vé)
DECLARE @sy INT = (
    SELECT sc.ScreeningID FROM dbo.Screenings sc
    JOIN dbo.Rooms r ON r.RoomID = sc.RoomID
    WHERE r.RoomName = N'P07' AND sc.StartTime = DATEADD(MINUTE, 960, DATEADD(DAY, 1, @today)));
DECLARE @b BIGINT;

-- Đơn 1: user1 đã thanh toán 4 ghế E5-E8 của suất X
INSERT dbo.Bookings (UserID, TotalAmount, [Status]) VALUES (@u1, 0, 'CONFIRMED');
SET @b = SCOPE_IDENTITY();
INSERT dbo.Tickets (BookingID, ScreeningID, SeatID, Price, [Status])
SELECT @b, @sx, s.SeatID, sc.BasePrice, 'SOLD'
FROM dbo.Screenings sc JOIN dbo.Seats s ON s.RoomID = sc.RoomID
WHERE sc.ScreeningID = @sx AND s.RowLabel = 'E' AND s.SeatNumber BETWEEN 5 AND 8;
UPDATE dbo.Bookings SET TotalAmount = (SELECT SUM(Price) FROM dbo.Tickets WHERE BookingID = @b) WHERE BookingID = @b;
INSERT dbo.Payments (BookingID, Amount, PaymentMethod, PaymentStatus, TransactionCode, PaidAt)
SELECT @b, TotalAmount, 'VNPAY', 'SUCCESS', N'DEMO-0001', SYSDATETIME() FROM dbo.Bookings WHERE BookingID = @b;

-- Đơn 2: user2 đang giữ chỗ 2 ghế F1-F2 của suất X (hết hạn sau 10 phút kể từ lúc chạy script)
INSERT dbo.Bookings (UserID, TotalAmount, [Status], ExpiresAt)
VALUES (@u2, 0, 'PENDING', DATEADD(MINUTE, 10, SYSDATETIME()));
SET @b = SCOPE_IDENTITY();
INSERT dbo.Tickets (BookingID, ScreeningID, SeatID, Price, [Status])
SELECT @b, @sx, s.SeatID, sc.BasePrice, 'HELD'
FROM dbo.Screenings sc JOIN dbo.Seats s ON s.RoomID = sc.RoomID
WHERE sc.ScreeningID = @sx AND s.RowLabel = 'F' AND s.SeatNumber BETWEEN 1 AND 2;
UPDATE dbo.Bookings SET TotalAmount = (SELECT SUM(Price) FROM dbo.Tickets WHERE BookingID = @b) WHERE BookingID = @b;

-- Đơn 3: user2 mua gần hết ghế suất Y (chỉ còn A1-A3)
INSERT dbo.Bookings (UserID, TotalAmount, [Status]) VALUES (@u2, 0, 'CONFIRMED');
SET @b = SCOPE_IDENTITY();
INSERT dbo.Tickets (BookingID, ScreeningID, SeatID, Price, [Status])
SELECT @b, @sy, s.SeatID, sc.BasePrice, 'SOLD'
FROM dbo.Screenings sc JOIN dbo.Seats s ON s.RoomID = sc.RoomID
WHERE sc.ScreeningID = @sy AND NOT (s.RowLabel = 'A' AND s.SeatNumber <= 3);
UPDATE dbo.Bookings SET TotalAmount = (SELECT SUM(Price) FROM dbo.Tickets WHERE BookingID = @b) WHERE BookingID = @b;
INSERT dbo.Payments (BookingID, Amount, PaymentMethod, PaymentStatus, TransactionCode, PaidAt)
SELECT @b, TotalAmount, 'MOMO', 'SUCCESS', N'DEMO-0003', SYSDATETIME() FROM dbo.Bookings WHERE BookingID = @b;
GO

SELECT (SELECT COUNT(*) FROM dbo.Rooms)      AS Phong,
       (SELECT COUNT(*) FROM dbo.Seats)      AS Ghe,
       (SELECT COUNT(*) FROM dbo.Movies)     AS Phim,
       (SELECT COUNT(*) FROM dbo.Screenings) AS SuatChieu,
       (SELECT COUNT(*) FROM dbo.Tickets)    AS Ve;
GO
